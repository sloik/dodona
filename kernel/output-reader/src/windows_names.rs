//! Enumerate the opened directory with the Windows directory cursor.
use cap_std::fs::Dir;
use std::ffi::OsString;
use std::io;
use std::mem::offset_of;
use std::os::windows::ffi::OsStringExt;
use std::os::windows::io::AsRawHandle;
use windows_sys::Win32::Foundation::ERROR_NO_MORE_FILES;
use windows_sys::Win32::Storage::FileSystem::{
    FileFullDirectoryInfo, FileFullDirectoryRestartInfo, GetFileInformationByHandleEx,
    FILE_FULL_DIR_INFO,
};

pub(super) fn each_name(
    dir: &Dir,
    mut visit: impl FnMut(OsString) -> io::Result<()>,
) -> io::Result<()> {
    let mut words = vec![0u64; 2048];
    let byte_len = std::mem::size_of_val(words.as_slice());
    // The byte slice covers the same initialized allocation. A u64 has no
    // invalid bit pattern, and its alignment meets the directory query's ABI.
    let buffer =
        unsafe { std::slice::from_raw_parts_mut(words.as_mut_ptr().cast::<u8>(), byte_len) };
    let mut query = FileFullDirectoryRestartInfo;
    loop {
        buffer.fill(0);
        // The borrowed handle stays valid for the call. The aligned, initialized
        // buffer is writable for exactly the requested number of bytes.
        let ok = unsafe {
            GetFileInformationByHandleEx(
                dir.as_raw_handle(),
                query,
                buffer.as_mut_ptr().cast(),
                buffer.len() as u32,
            )
        };
        if ok == 0 {
            let error = io::Error::last_os_error();
            return if error.raw_os_error() == Some(ERROR_NO_MORE_FILES as i32) {
                Ok(())
            } else {
                Err(error)
            };
        }
        parse_batch(buffer, &mut visit)?;
        query = FileFullDirectoryInfo;
    }
}

fn parse_batch(
    mut bytes: &[u8],
    visit: &mut impl FnMut(OsString) -> io::Result<()>,
) -> io::Result<()> {
    const NAME: usize = offset_of!(FILE_FULL_DIR_INFO, FileName);
    const LENGTH: usize = offset_of!(FILE_FULL_DIR_INFO, FileNameLength);
    loop {
        let header = bytes.get(..NAME).ok_or_else(bad_record)?;
        let next = u32::from_le_bytes(header[..4].try_into().expect("four header bytes")) as usize;
        let length = u32::from_le_bytes(
            header[LENGTH..LENGTH + 4]
                .try_into()
                .expect("four length bytes"),
        ) as usize;
        let end = NAME.checked_add(length).ok_or_else(bad_record)?;
        let name = bytes
            .get(NAME..end)
            .filter(|name| !name.is_empty() && name.len().is_multiple_of(2))
            .ok_or_else(bad_record)?;
        if next != 0 && (next < end || !next.is_multiple_of(8) || next >= bytes.len()) {
            return Err(bad_record());
        }
        let utf16: Vec<u16> = name
            .chunks_exact(2)
            .map(|p| u16::from_le_bytes([p[0], p[1]]))
            .collect();
        let name = OsString::from_wide(&utf16);
        if name != "." && name != ".." {
            visit(name)?;
        }
        if next == 0 {
            return Ok(());
        }
        bytes = &bytes[next..];
    }
}

fn bad_record() -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidData,
        "invalid directory enumeration record",
    )
}
