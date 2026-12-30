'use strict';
// A door with a lock. Its key turns only while the door is closed.
class Door {
  constructor() {
    this.open = false;
    this.locked = false;
  }

  push() {
    if (!this.locked) this.open = true;
  }

  pull() {
    this.open = false;
  }

  turnKey() {
    if (!this.open) this.locked = !this.locked;
  }
}

module.exports = { Door };
