"""Terminal version of the notebook helpers: `fl-workshop setup` and `fl-workshop dashboard`.

Runs are launched with Flower's own command, `flwr run`, exactly as in the notebook.
This CLI only prepares the terminal and serves the dashboard.

Linux / macOS (bash, zsh), from the repository root:

    eval "$(uv run fl-workshop setup)"        # once per terminal
    flwr run app --stream --run-config "run-name='iid' partitioning='iid'"
    fl-workshop dashboard iid --view network  # in a second terminal

Windows PowerShell:

    uv run fl-workshop setup | Out-String | Invoke-Expression
    flwr run app --stream --run-config "run-name='iid' partitioning='iid'"
    fl-workshop dashboard iid --view network

`setup` does what `viz.setup()` does in the notebook (environment, simulated federation,
data check), then prints shell code that applies the environment to the calling shell:
a child process cannot change its parent's environment, hence the `eval`. Messages go
to stderr, so only the shell code is evaluated.

`dashboard` serves the dashboard in the foreground (Ctrl+C to stop). If it already runs
on this user's port (from the notebook or another terminal), it only prints the link.
"""

import argparse
import contextlib
import os
import shlex
import sys
import time
import urllib.request
import webbrowser

from flworkshop import dashboard_server, viz
from flworkshop.paths import REPO_ROOT

DEFAULT_CPUS = 5    # same value as `viz.setup(cpus=5)` in notebooks/simulation.ipynb
VIEWS = ("together", "run", "network", "compare")
EXPORTED = (*viz.ENV, "FLWR_LOCAL_SUPERLINK_HTTP_API_PORT", "FLWR_LOCAL_CONTROL_API_PORT")


def _log(message: str = "") -> None:
    print(message, file=sys.stderr)


def _shell_code(shell: str) -> str:
    """Code that gives the calling shell the environment `viz.prepare()` set here."""
    bindir = os.path.dirname(sys.executable)
    if shell == "powershell":
        def q(value: str) -> str:
            return "'" + value.replace("'", "''") + "'"
        lines = [f"$env:{k} = {q(os.environ[k])}" for k in EXPORTED]
        lines.append(f"$env:PATH = {q(bindir + os.pathsep)} + $env:PATH")
        lines.append(f"Set-Location -LiteralPath {q(str(REPO_ROOT))}")
    else:
        lines = [f"export {k}={shlex.quote(os.environ[k])}" for k in EXPORTED]
        lines.append(f'export PATH={shlex.quote(bindir)}:"$PATH"')
        lines.append(f"cd {shlex.quote(str(REPO_ROOT))}")
    return "\n".join(lines)


def cmd_setup(args: argparse.Namespace) -> int:
    with contextlib.redirect_stdout(sys.stderr):   # stdout is reserved for the shell code
        viz.prepare(args.clients, args.cpus)
    if sys.stdout.isatty():
        # Not captured by eval / Invoke-Expression: the environment cannot be applied.
        _log()
        _log("Setup done, but this terminal does not have the environment yet. Run instead:")
        if args.shell == "powershell":
            _log("  uv run fl-workshop setup | Out-String | Invoke-Expression")
        else:
            _log('  eval "$(uv run fl-workshop setup)"')
        return 1
    print(_shell_code(args.shell))
    _log(f"Terminal ready: `flwr run app ...` works from {REPO_ROOT}")
    return 0


def _running(port: int) -> bool:
    """Is a workshop dashboard already answering on this port?"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/runs", timeout=1) as r:
            return r.status == 200
    except OSError:
        return False


def _print_link(port: int, name: str | None, view: str, open_browser: bool) -> None:
    address = viz.link(port, name, view)
    print(f"Dashboard{f' on {name}' if name else ''}: {address}")
    if os.environ.get("JUPYTERHUB_SERVICE_PREFIX"):
        print("On the hub: add this path after the hub address in your browser.")
    elif open_browser:
        webbrowser.open(address)


def cmd_dashboard(args: argparse.Namespace) -> int:
    port = args.port or viz.user_ports()["dashboard"]
    if _running(port):
        _print_link(port, args.run, args.view, args.open)
        return 0
    port = dashboard_server.start(port)
    _print_link(port, args.run, args.view, args.open)
    print("Updated every round. Press Ctrl+C to stop the dashboard.")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fl-workshop",
        description="Terminal helpers for the workshop. Runs are launched with `flwr run`.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("setup", help="prepare this terminal: environment, federation, data")
    p.add_argument("--clients", type=int, default=5, help="simulated clients (default 5)")
    p.add_argument("--cpus", type=int, default=DEFAULT_CPUS,
                   help=f"CPUs for the whole simulation (default {DEFAULT_CPUS})")
    p.add_argument("--shell", choices=("sh", "powershell"),
                   default="powershell" if os.name == "nt" else "sh",
                   help="syntax of the printed code (default: powershell on Windows)")
    p.set_defaults(func=cmd_setup)

    p = sub.add_parser("dashboard", help="serve the dashboard, or print its link")
    p.add_argument("run", nargs="?", help="run name (default: follow the latest run)")
    p.add_argument("--view", choices=VIEWS, default="together", help="tab to open")
    p.add_argument("--port", type=int, help="port (default: this user's port)")
    p.add_argument("--open", action="store_true", help="open it in the browser")
    p.set_defaults(func=cmd_dashboard)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
