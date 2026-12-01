from pathlib import Path

from runar_ui.steamart import find_shortcut_appid, install_art, main, parse_binary_vdf


def enc_map(d):
    out = b""
    for k, v in d.items():
        kb = k.encode() + b"\0"
        if isinstance(v, dict):
            out += b"\x00" + kb + enc_map(v)
        elif isinstance(v, str):
            out += b"\x01" + kb + v.encode() + b"\0"
        else:
            out += b"\x02" + kb + (v & 0xFFFFFFFF).to_bytes(4, "little")
    return out + b"\x08"


VDF = enc_map({"shortcuts": {
    "0": {"appid": -123456789, "AppName": "Other Game", "Exe": '"/usr/bin/x"', "tags": {}},
    "1": {"appid": -987654321, "appname": "Runar-Deck", "Exe": '"/home/deck/runar-deck/ui-venv/bin/runar-deck"', "tags": {"0": "Hacking"}},
}}) + b"\x08"


def test_parse_and_find():
    d = parse_binary_vdf(VDF)
    assert d["shortcuts"]["1"]["tags"]["0"] == "Hacking"
    assert find_shortcut_appid(d, "Runar-Deck") == (-987654321) & 0xFFFFFFFF
    assert find_shortcut_appid(d, "Nope") is None


def setup_steam(tmp_path, vdf=VDF):
    cfg = tmp_path / "Steam" / "userdata" / "1234" / "config"
    cfg.mkdir(parents=True)
    (cfg / "shortcuts.vdf").write_bytes(vdf)
    art = tmp_path / "art"
    art.mkdir()
    for n in ("capsule.png", "header.png", "hero.png", "logo.png"):
        (art / n).write_bytes(n.encode())
    return tmp_path / "Steam", art


def test_install_art_copies_four_files(tmp_path):
    steam, art = setup_steam(tmp_path)
    written = install_art(str(steam), "Runar-Deck", str(art))
    appid = (-987654321) & 0xFFFFFFFF
    names = sorted(p.name for p in written)
    assert names == sorted([f"{appid}p.png", f"{appid}.png", f"{appid}_hero.png", f"{appid}_logo.png"])
    grid = steam / "userdata" / "1234" / "config" / "grid"
    assert (grid / f"{appid}p.png").read_bytes() == b"capsule.png"


def test_main_exit_codes(tmp_path):
    steam, art = setup_steam(tmp_path)
    assert main(["--steam-root", str(steam), "--name", "Runar-Deck", "--art-dir", str(art)]) == 0
    assert main(["--steam-root", str(steam), "--name", "Missing", "--art-dir", str(art)]) == 1


def test_corrupt_vdf_is_skipped(tmp_path):
    steam, art = setup_steam(tmp_path, vdf=b"\x00shortcuts\x00\x09junk")
    assert install_art(str(steam), "Runar-Deck", str(art)) == []


def test_deeply_nested_vdf_is_skipped(tmp_path):
    steam, art = setup_steam(tmp_path, vdf=b"\x00a\x00" * 5000)
    assert install_art(str(steam), "Runar-Deck", str(art)) == []


def test_remove_art_deletes_installed_files(tmp_path):
    from runar_ui.steamart import remove_art

    steam, art = setup_steam(tmp_path)
    written = install_art(str(steam), "Runar-Deck", str(art))
    assert len(written) == 4 and all(p.exists() for p in written)
    removed = remove_art(str(steam), "Runar-Deck")
    assert sorted(removed) == sorted(written)
    assert not any(p.exists() for p in written)
    assert remove_art(str(steam), "Runar-Deck") == []


def test_main_remove_flag(tmp_path, capsys):
    steam, art = setup_steam(tmp_path)
    install_art(str(steam), "Runar-Deck", str(art))
    assert main(["--steam-root", str(steam), "--name", "Runar-Deck", "--remove"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 4 and not any(Path(p).exists() for p in out)
