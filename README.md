# dotmgr

A tiny dotfiles manager. Your configs live in one git repository; `dotmgr` symlinks them into your home directory and can undo every link again.

Written in Python, standard library only, no dependencies. It exists because I wanted something I could read in one sitting instead of a framework: a JSON manifest, real symlinks, and a backup of anything it replaces.

## How it works

A manifest maps a file inside your dotfiles repository to its place in `$HOME`:

```json
{
  "version": 1,
  "entries": [
    {
      "source": "/home/ammar/dotfiles/bashrc",
      "target": "/home/ammar/.bashrc"
    }
  ]
}
```

The manifest lives at `~/.config/dotmgr/manifest.json` unless you pass `--manifest`.

## Install

```bash
git clone https://github.com/ammar-root/dotmgr.git
cd dotmgr
install -Dm755 dotmgr.py ~/.local/bin/dotmgr
```

## Usage

```bash
# track a file (nothing is linked yet)
dotmgr add ~/dotfiles/bashrc ~/.bashrc

# create the symlinks
dotmgr link --dry-run     # see what would happen
dotmgr link

# what is the current state?
dotmgr status

# remove the symlinks again
dotmgr unlink

# stop tracking a file
dotmgr remove ~/.bashrc
```

Example `status` output:

```
STATE    TARGET              SOURCE
-------- ------------------- ---------------------------
linked   /home/ammar/.bashrc  /home/ammar/dotfiles/bashrc
conflict /home/ammar/.vimrc   /home/ammar/dotfiles/vimrc
missing  /home/ammar/.zshrc   /home/ammar/dotfiles/zshrc
```

### States

| State | Meaning |
| --- | --- |
| `linked` | the target is a symlink pointing at the tracked source |
| `wrong-link` | the target is a symlink, but somewhere else |
| `conflict` | the target is a real file or directory, not a symlink |
| `missing` | the target does not exist yet |

### Safety

- `link` never deletes a real file. A conflicting target is renamed to `<name>.bak.<timestamp>` before the symlink is created.
- `--dry-run` reports the action without touching the filesystem.
- `unlink` only removes symlinks it owns; a real file at the target path is left alone.
- `link` exits with status 1 when a tracked source file is missing, so it is safe to use in scripts.

## Tests

```bash
python3 -m unittest -v
```

21 tests cover the manifest, duplicate detection, linking, backup on conflict, dry runs, unlinking, and the CLI flow end to end.

## Requirements

Python 3.9 or newer. Linux, macOS or any system with symlinks.

## License

MIT. See [LICENSE](LICENSE).
