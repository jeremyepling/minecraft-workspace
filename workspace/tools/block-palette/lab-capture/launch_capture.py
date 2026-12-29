"""Compile a minimal driver and launch the locally cached vanilla Java 26.3 client."""
import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

VERSION = "26.3"
SCRIPT = Path(__file__).resolve().parent
WINDOWS_NO_CONSOLE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def classpath():
    cache = Path.home()/".gradle/caches"
    installed = Path(os.environ["APPDATA"])/".minecraft"
    artifacts=cache/"neoformruntime/artifacts"
    # The NeoForm client and its manifest are a matched pair. The launcher's
    # manifest for the same version can receive later native library updates.
    metadata=artifacts/f"minecraft_{VERSION}_version_manifest.json"
    if not metadata.is_file():
        metadata=installed/f"versions/{VERSION}/{VERSION}.json"
    manifest = json.loads(metadata.read_text())
    jars = [artifacts/f"minecraft_{VERSION}_client.jar"]
    for lib in manifest["libraries"]:
        rules = lib.get("rules", [])
        if rules and not any(r["action"]=="allow" and r.get("os",{}).get("name","windows")=="windows" for r in rules):
            continue
        group,artifact,version,*classifier=lib["name"].split(":")
        if classifier and classifier[0].startswith("natives-") and classifier[0]!="natives-windows":
            continue
        rel = Path(lib["downloads"]["artifact"]["path"])
        jar = installed/"libraries"/rel
        if not jar.exists():
            jar = next((cache/"modules-2/files-2.1"/group/artifact/version).glob("*/"+rel.name))
        jars.append(jar)
    return jars,cache/"neoformruntime/assets",manifest["assetIndex"]["id"]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab",required=True,type=Path)
    parser.add_argument("--compile-only",action="store_true")
    parser.add_argument("--rear-only",action="store_true",help="Capture an independent rear view from a private copy of the completed lab world.")
    args=parser.parse_args()
    lab=args.lab.resolve()
    game=lab/("client-rear" if args.rear_only else "client")
    classes=lab/"driver-classes"
    classes.mkdir(parents=True,exist_ok=True)
    jars,assets,index=classpath()
    cp=os.pathsep.join(map(str,jars))
    subprocess.run(["javac","-encoding","UTF-8","-proc:none","-cp",cp,"-d",str(classes),str(SCRIPT/"PaletteCapture.java")],check=True,creationflags=WINDOWS_NO_CONSOLE)
    if args.compile_only:
        return
    src=lab/("client/saves/Palette Lab" if args.rear_only else "fixture/saves/Palette Lab")
    save=game/"saves/Palette Lab"
    if not save.exists():
        shutil.copytree(src,save)
    # Isolated offline run; a closed failed attempt can be resumed in this lab.
    (game/"options.txt").write_text(
        "version:5023\nonboardAccessibility:false\ntutorialStep:none\npauseOnLostFocus:false\n"
        "renderDistance:8\nsimulationDistance:5\nmaxFps:60\nfullscreen:false\nenableVsync:false\n"
        "bobView:false\nfovEffectScale:0.0\n",encoding="utf8")
    guard = SCRIPT.parents[2] / ".tools" / "mouse" / "mouse.jar"
    if not guard.is_file():
        raise RuntimeError("Install the workspace playtest mouse guard before rendering")
    cmd=["java",f"-javaagent:{guard}=hidden","-Xms256m","-Xmx2200m","-XX:StackShadowPages=32","--enable-native-access=ALL-UNNAMED",
         "--add-exports=java.base/jdk.internal.misc=ALL-UNNAMED",f"-Dpalette.capture.dir={lab/'captures'}",
         f"-Dpalette.capture.rear={str(args.rear_only).lower()}",
         "-cp",str(classes)+os.pathsep+cp,"PaletteCapture","--version",VERSION,"--username","PaletteCamera",
         "--uuid","6fccff8cfe944284bc8de729b70d9f36","--accessToken","0","--versionType","release",
         "--gameDir",str(game),"--assetsDir",str(assets),"--assetIndex",index,"--width","1440","--height","900",
         "--quickPlaySingleplayer",save.name]
    views_path=lab/"views.json"
    names=[v["id"] for v in json.loads(views_path.read_text())] if views_path.exists() else (
        ("rear",) if args.rear_only else ("front","left","right","elevated"))
    with (lab/("rear-client-run.log" if args.rear_only else "client-run.log")).open("w",encoding="utf8") as log:
        subprocess.run(cmd,cwd=game,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=max(420,len(names)*20+120),creationflags=WINDOWS_NO_CONSOLE)
    missing=[n for n in names if not (lab/"captures"/(n+".png")).exists()]
    if missing:
        raise RuntimeError(f"Client exited without captures: {missing}")


if __name__=="__main__":
    main()
