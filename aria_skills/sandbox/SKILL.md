# aria-sandbox

A small computer of your own, apart from everything else: try code, test an idea, read a feed, make a chart.

- Your files are in `/workspace`, the folder every call starts in. They stay between calls and restarts.
- Python 3.14 with numpy, pandas, scikit-learn, matplotlib, httpx, beautifulsoup4, lxml, feedparser and pytest.
- More packages: `run_code` with `import subprocess, sys; subprocess.run([sys.executable, "-m", "pip", "install", "<name>"])`.
- The internet is reachable for public addresses on ports 80 and 443. The house network, the database and the other
  services are not, and code that names a key or a password is refused.
- 512 MB of memory, one processor, 120 seconds a call.

## Tools
- `run_code`: run Python. `exit_code` 0 means it ran to its end; read `stderr` when it is not.
- `write_file`, `read_file`: a file of `/workspace`. A file that was not written answers a failure.
- `save_file`: copies a file of `/workspace` into your own files, text or picture, up to 1.4 MB. You need not read it first or
  write its content again: `sandbox__save_file({"path": "chart.svg", "ticket_id": "goal-1a2b3c4d"})`. The answer is a receipt with the path.
- `run_tests`: pytest on a file or folder.

## Good use
Write the idea, then the smallest test that could prove it wrong, run it, and keep the output as evidence. A result
worth keeping can go to your files: a file you made with `save_file`, words of your own with `api_client__write_artifact`.
The sandbox is a workbench, not an archive.
