"""Tracked-source scope and declared dependency/toolchain inventory only.

This does not fetch packages, install compilers, scan vulnerabilities, sign
artifacts, or establish that a declared compiler ran. Native proof/lint/build
evidence remains a separate gate.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import pathlib
import subprocess
import tomllib

MAX_FILE = 2 * 1024 * 1024
SOURCE_SUFFIX = {".py":"python", ".c":"c_cpp", ".h":"c_cpp", ".cc":"c_cpp", ".cpp":"c_cpp", ".hpp":"c_cpp",
                 ".rt":"rattle", ".antt":"antt", ".blood":"blood"}
MANIFEST_NAMES = {"pyproject.toml","requirements.txt","requirements-dev.txt","poetry.lock","uv.lock","Pipfile","Pipfile.lock",
                  "package.blood","workspace.blood","package.lock","MODULE.bazel","MODULE.bazel.lock","BUILD.bazel","WORKSPACE",
                  "Cargo.toml","Cargo.lock","package.json","package-lock.json","go.mod","go.sum"}
DENIED_SUFFIXES = {".key",".pem",".p12",".pfx",".sqlite",".sqlite3",".db",".safetensors",".gguf",".pt",".pth"}
DENIED_NAMES = {".env","id_rsa","id_ed25519","credentials.json","secrets.json"}

def checked_path(text: str) -> pathlib.PurePosixPath:
    p=pathlib.PurePosixPath(text)
    if not text or p.is_absolute() or str(p)!=text or any(x in (".","..") for x in p.parts):
        raise ValueError("noncanonical tracked path")
    if any(ord(x)<32 or ord(x)==127 for x in text):
        raise ValueError("control character in a tracked path")
    if p.name.lower() in DENIED_NAMES or p.name.lower().startswith(".env.") and p.name.lower()!=".env.example" or p.suffix.lower() in DENIED_SUFFIXES:
        raise ValueError("private/runtime artifact path is not a public research input")
    return p

def tracked(root: pathlib.Path) -> list[pathlib.PurePosixPath]:
    raw=subprocess.check_output(["git","ls-files","--stage","-z"],cwd=root)
    out=[]
    for line in raw.split(b"\0"):
        if not line: continue
        meta,path=line.split(b"\t",1)
        mode,_,stage=meta.split()
        if mode not in (b"100644",b"100755") or stage!=b"0":
            raise ValueError("symlink/submodule/unmerged index entry is not admitted")
        p=checked_path(path.decode("utf-8",errors="strict"))
        f=root.joinpath(*p.parts)
        if f.is_symlink() or not f.is_file() or f.stat().st_size>MAX_FILE:
            raise ValueError("nonregular or oversized tracked file")
        out.append(p)
    if not out or len(set(out))!=len(out):
        raise ValueError("empty or duplicate tracked inventory")
    if subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],cwd=root):
        raise ValueError("modified tracked worktree")
    return sorted(out)

def inventory(root: pathlib.Path, paths: list[pathlib.PurePosixPath]) -> dict:
    counts={x:0 for x in sorted(set(SOURCE_SUFFIX.values()))}
    product_python=0
    manifests=[]
    build_requires=[]
    runtime_deps=[]
    for p in paths:
        lang=SOURCE_SUFFIX.get(p.suffix.lower())
        if lang:
            counts[lang]+=1
            if lang=="python" and p.parts[0]!="security":
                product_python+=1
        if p.name in MANIFEST_NAMES or p.name.startswith("requirements") and p.suffix==".txt":
            data=root.joinpath(*p.parts).read_bytes()
            manifests.append({"path":str(p),"sha256":hashlib.sha256(data).hexdigest()})
            if p.name=="pyproject.toml":
                obj=tomllib.loads(data.decode("utf-8"))
                build_requires.extend(obj.get("build-system",{}).get("requires",[]))
                runtime_deps.extend(obj.get("project",{}).get("dependencies",[]))
    # Do not publish dependency values, environment variables, or machine paths.
    return {
        "tracked_file_count":len(paths),
        "languages":counts,"python_non_security_count":product_python,
        "dependency_and_compiler_manifest_digests":manifests,
        "python_declared_runtime_dependency_count":len(runtime_deps),
        "python_declared_build_requirement_count":len(build_requires),
        "license_file_present":any(p.name in ("LICENSE","LICENSE.md","LICENSE.txt","COPYING") for p in paths),
        "native_compiler_execution":"not run by source-security workflow",
        "native_vulnerability_and_sast_coverage":"unsupported Rattle/Blood/AnTT; review independently; native proof/lint/build gates separate",
        "sca":"PR dependency-review supported graph deltas only; source SBOM not installed dependency or compiler/runtime inventory",
    }

def archive_file_digest(root: pathlib.Path, p: pathlib.PurePosixPath) -> str:
    f=root.joinpath(*p.parts)
    if f.is_symlink() or not f.is_file() or f.resolve()!=f.absolute() or f.stat().st_size>MAX_FILE:
        raise ValueError("nonregular or oversized archive/source file")
    with f.open("rb") as stream:
        data=stream.read(MAX_FILE+1)
    if len(data)>MAX_FILE:
        raise ValueError("oversized archive/source file")
    return hashlib.sha256(data).hexdigest()

def check_archive(root: pathlib.Path, paths: list[pathlib.PurePosixPath], source_root: pathlib.Path) -> None:
    if not root.is_dir() or root.is_symlink() or not source_root.is_dir() or source_root.is_symlink():
        raise ValueError("invalid archive/source root")
    seen=set()
    for f in root.rglob("*"):
        if f.is_symlink() or not(f.is_file() or f.is_dir()):
            raise ValueError("nonregular archive object")
        if f.is_file(): seen.add(checked_path(f.relative_to(root).as_posix()))
    if seen!=set(paths): raise ValueError("source archive differs from tracked inventory")
    for p in sorted(seen):
        if archive_file_digest(root,p)!=archive_file_digest(source_root,p):
            raise ValueError("source archive content differs from tracked inventory")

def main() -> None:
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",required=True,type=pathlib.Path)
    parser.add_argument("--archive-root",type=pathlib.Path)
    args=parser.parse_args()
    root=pathlib.Path.cwd()
    paths=tracked(root)
    if args.archive_root: check_archive(args.archive_root,paths,root)
    result=inventory(root,paths)
    result["source_archive_path_and_sha256_verified"]=args.archive_root is not None
    result["source_commit"]=subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip()
    args.out.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("Source inventory complete; no native SAST/runtime SCA or DAST claimed.")
if __name__=="__main__": main()
