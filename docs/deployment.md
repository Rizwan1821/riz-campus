# Operating RIZ Campus

## Linux

Use a maintained Python 3.12 installation with venv support. From the project directory:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python run.py --demo --port 8783
```

On Windows, use the equivalent commands in the README. Select the extracted repository directory in **VS Code → File → Open Folder**. The integrated terminal opens in that directory.

## Configuration

Use `python run.py --port 8783` for a private local instance. Four launch links represent two synthetic students, faculty and a department operator. Class and exam entry times use India Standard Time. Imported calendar files contain UTC events readable in common calendar software.

The default store is under `~/.local/share/riz-campus/demo` or `~/.local/share/riz-campus/personal`. Pass `--data PATH` to choose another private directory. A mode marker prevents accidental opening of a demo store as a personal store. A different port can be supplied at startup. A stable port is preferable for browser persistence.

## Backup and update

Close the process with Ctrl+C. Back up the entire private data directory and any separately configured input/workspace directories that you need. Put backups on a separate protected device. Keep recovery credentials separately where applicable. Test restoration into a fresh directory before replacing working data.

Check out a new release in a separate directory, install its locked dependencies, and run the tests. Launch it with a copy of your data and a different port. Preserve the previous version and its matching backup for rollback. No paid service is needed to run the local workflow.

## Troubleshooting

If a browser shows an access error, open the full link from the current terminal. If the port is already in use, select another port or close the previous instance. If a role cannot view a record, check the launch role and the record's visibility. For permission or disk errors, choose a private writable data directory and confirm available disk space.
