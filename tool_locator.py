#!/usr/bin/env python3
"""
Find security tools wherever they were installed — not just on PATH.

On a Steam Deck (SteamOS's read-only root) tools usually arrive one of three
ways, and none of them lands a plain `nikto`/`sqlmap`/`zap.sh` on PATH:

  * Flatpak   — e.g. ZAP is `org.zaproxy.ZAP`, exported as a launcher script in
                /var/lib/flatpak/exports/bin (system) or
                ~/.local/share/flatpak/exports/bin (user).
  * GitHub    — a clone gives `sqlmap/sqlmap.py` or `nikto/program/nikto.pl`.
  * ~/.local/bin, ~/go/bin — user-level installs that a service's thin PATH misses.

Lookup order for a tool:
  1. Env override  RAGNAR_<TOOL>_PATH   (e.g. RAGNAR_SQLMAP_PATH=~/x/sqlmap.py)
  2. Each alias on PATH, then in the extra bin dirs below (incl. Flatpak exports)
  3. Common GitHub-clone locations under the home dirs, ~/tools, /opt, etc.

Pure standard library, never raises.
"""
from __future__ import annotations

import glob
import os
import shutil

_HERE = os.path.dirname(os.path.abspath(__file__))


def _homes():
    homes = [os.path.expanduser("~")]
    # A root/system service still finds tools the `deck` user installed.
    homes += sorted(glob.glob("/home/*"))
    seen, out = set(), []
    for h in homes:
        if h and h not in seen and os.path.isdir(h):
            seen.add(h)
            out.append(h)
    return out


def _bin_dirs():
    dirs = ["/usr/bin", "/usr/local/bin", "/usr/sbin", "/bin", "/sbin",
            "/snap/bin", "/var/lib/flatpak/exports/bin"]
    for h in _homes():
        dirs += [os.path.join(h, ".local", "bin"),
                 os.path.join(h, "go", "bin"),
                 os.path.join(h, ".local", "share", "flatpak", "exports", "bin")]
    return dirs


# Names a tool may be installed under. Flatpak app IDs are their exported
# launcher names.
_ALIASES = {
    "zap": ["zap.sh", "zap", "zaproxy", "owasp-zap", "org.zaproxy.ZAP"],
    "sqlmap": ["sqlmap", "sqlmap.py"],
    "nikto": ["nikto", "nikto.pl"],
}

# Paths inside a git clone / unpacked release, relative to a search root.
_CLONE_PATHS = {
    "sqlmap": ["sqlmap/sqlmap.py", "sqlmap-dev/sqlmap.py", "sqlmap*/sqlmap.py"],
    "nikto": ["nikto/program/nikto.pl", "nikto*/program/nikto.pl"],
    "zap": ["zap/zap.sh", "zaproxy/zap.sh", "ZAP*/zap.sh", "zaproxy*/zap.sh"],
}


def _clone_roots():
    roots = [os.path.join(_HERE, "tools"), "/opt", "/usr/share", "/usr/local/share"]
    for h in _homes():
        roots += [h] + [os.path.join(h, d) for d in
                        ("tools", "git", "src", "opt", "Downloads", "github")]
    return roots


def _usable(path):
    return bool(path) and os.path.isfile(path)


def find_tool(name):
    """Absolute path to tool `name`, or None if it can't be found."""
    try:
        env = os.environ.get(f"RAGNAR_{name.upper().replace('-', '_').replace('.', '_')}_PATH")
        if env:
            env = os.path.expanduser(env)
            if _usable(env):
                return env

        aliases = _ALIASES.get(name, [name])
        for alias in aliases:
            p = shutil.which(alias)
            if p:
                return p
        for d in _bin_dirs():
            for alias in aliases:
                cand = os.path.join(d, alias)
                if _usable(cand):
                    return cand

        for root in _clone_roots():
            for rel in _CLONE_PATHS.get(name, ()):
                for cand in sorted(glob.glob(os.path.join(root, rel))):
                    if _usable(cand):
                        return cand
    except Exception:
        pass
    return None


def is_flatpak_launcher(path):
    """True when `path` is a Flatpak exported launcher (runs sandboxed)."""
    return bool(path) and "/flatpak/exports/bin/" in path


if __name__ == "__main__":
    import sys
    names = sys.argv[1:] or ["zap", "sqlmap", "nikto", "nuclei", "nmap", "whatweb"]
    for n in names:
        print(f"{n:10} {find_tool(n) or '-- not found --'}")
