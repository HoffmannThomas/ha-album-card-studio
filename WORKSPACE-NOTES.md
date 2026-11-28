# Album Card Studio workspace notes

## Cloud and Windows checkouts

The repository was checked out at `/workspace/scratch/1d7f2e0b53e0/ha-album-card-studio` in the cloud session. The enclosing scratch directory is outside the Git checkout. Run `git rev-parse --show-toplevel` from inside the checkout to find the repository root in a new session.

Windows File Explorer cannot open the cloud filesystem path directly. Creating a folder in the desktop client did not expose it to the cloud session. To work from a Windows folder, select it as the workspace in a local Codex session and open the same folder in File Explorer.

## Resume work on Windows

For a new clone, run this in PowerShell from the folder where you want the repository folder created:

```powershell
git clone --branch studio-ui-refinements https://github.com/HoffmannThomas/ha-album-card-studio.git
```

From an existing clone, run:

```powershell
git fetch origin
git switch studio-ui-refinements
git pull --ff-only
```

Git transfers committed changes. A ZIP of a cloud checkout can carry uncommitted files when a file snapshot is needed.

## Studio UI refinements

- The Tags view groups Home Assistant registration and NFC write status together. A prior tag scan appears as **Scanned**. **Verified** indicates a matching verification scan.
- Cover Studio shows sorting when there are at least two results. An empty sheet shows guidance and disables the handoff to NFC Writer. The handoff becomes available once the sheet contains a sticker and its dimensions are valid.
- The local Playwright smoke test uses simulated Home Assistant responses and covers all six tabs and the Cover Studio search-to-writer flow at 360, 718, and 1280 pixels. The local test directory is Git-ignored. The browser test could not complete in this session because the Chromium executable was unavailable.
