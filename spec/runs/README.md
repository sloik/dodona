# Recorded runs

The model checker's own output for every recorded run, unedited, one file per case. The files in [records/](records/) say which run supports which claim and give the hash of every model file it was run on.

A run supports a claim only while those hashes match the files in the repository. The repository checks enforce that.

Each file in [records/](records/) holds one entry, named by its `id`: which claims a recorded run supports, and the exact files it was run on. `tools/check_repo.py` fails if a claim is marked checked in `spec/CLAIMS.md` and no run with a file here still matches the files. `other_files` lists files outside the model directory that the result also depends on, such as the kernel's source; they are held to the same rule. `listed_defects`, where present, binds planted defects by content rather than a whole `defects.json`: for each kernel folder and defect name, the SHA-256 of that entry's canonical encoding (decision 0058); a run is current only while each named defect is still exactly one entry with that content.

The account of run `<n>`, written for a reader, is `run-<n>/README.md`, under the first heading `# Run <n>`. Every account has at least one entry and every entry has an account. There is no list of runs: the folders are the index.
