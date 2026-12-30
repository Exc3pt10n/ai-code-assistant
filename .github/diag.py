import subprocess, sys, tempfile, re
from pathlib import Path
sys.path[:0] = [".", "tests"]
from kern import office
from kern.plugins.vsto import addin, probe
from test_vsto import _vorlage
ps = "$c = New-SelfSignedCertificate -Subject 'CN=AICA Test' -Type CodeSigningCert -CertStoreLocation Cert:\\CurrentUser\\My; $c.Thumbprint"
d = subprocess.run([office.ocr._windows_ps(), "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout.strip()
exe = Path(addin.msbuild())
for name, e, mehr in (("32", exe, []), ("amd64", exe.parent / "amd64" / "MSBuild.exe", []), ("ohne VerifyClickOnce", exe, ["-p:VSTO_VerifyClickOnceSigningSettings=false"])):
    root = _vorlage(Path(tempfile.mkdtemp()) / "Mein Add-in")
    f = root / "Demo.csproj"
    t = f.read_text(encoding="utf-8-sig")
    f.write_text(t.replace("</Project>", f"<PropertyGroup><SignManifests>true</SignManifests><ManifestCertificateThumbprint>{d}</ManifestCertificateThumbprint></PropertyGroup></Project>"), encoding="utf-8-sig")
    out = tempfile.mkdtemp()
    r = subprocess.run([*probe.befehl(str(e), f, out), *mehr], capture_output=True, text=True, errors="replace", cwd=root)
    print("=====", name, r.returncode, sorted(p.name for p in Path(out).iterdir()))
    print("\n".join(dict.fromkeys(z.strip()[:500] for z in r.stdout.splitlines()))[:5000], flush=True)
ziel = next(iter(exe.parents[2].glob("Microsoft/VisualStudio/v*/OfficeTools/Microsoft.VisualStudio.Tools.Office.targets")))
print(ziel); print(ziel.read_text(encoding="utf-8-sig")[:26000])
