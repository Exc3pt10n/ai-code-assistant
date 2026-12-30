import subprocess, sys, tempfile, re
from pathlib import Path
sys.path[:0] = [".", "tests"]
from kern import office
from kern.plugins.vsto import addin, probe
from test_vsto import _vorlage
ps = "$c = New-SelfSignedCertificate -Subject 'CN=AICA Test' -Type CodeSigningCert -CertStoreLocation Cert:\\CurrentUser\\My; $c.Thumbprint"
d = subprocess.run([office.ocr._windows_ps(), "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout.strip()

import shutil
exe = Path(addin.msbuild())
vs = exe.parents[3]
ref = vs / "Common7/IDE/ReferenceAssemblies/v4.0"
print(sorted(p.name for p in ref.iterdir()))
print(sorted(p.name for p in (vs / "Common7/IDE/PrivateAssemblies").glob("Microsoft.VisualStudio.Tools.*")))
tools = next(iter((vs / "MSBuild/Microsoft/VisualStudio").glob("v*/OfficeTools")))
print(tools, sorted(p.name for p in tools.iterdir()))
def kopie(muster):
    z = Path(tempfile.mkdtemp()) / "OfficeTools"
    shutil.copytree(tools, z)
    for q in ref.glob(muster):
        if not (z / q.name).exists(): shutil.copy2(q, z)
    return [f"-p:VSToolsPath={z.parent}"]
def laden():
    t = Path(tempfile.mkdtemp()) / "vor.targets"
    dateien = "".join(f'System.Reflection.Assembly.LoadFrom(@"{q}");' for q in ref.glob("Microsoft.VisualStudio.Tools.Applications.*.dll"))
    t.write_text('<Project xmlns="http://schemas.microsoft.com/developer/msbuild/2003"><UsingTask TaskName="Vor" TaskFactory="RoslynCodeTaskFactory" AssemblyFile="$(MSBuildToolsPath)\\Microsoft.Build.Tasks.Core.dll"><Task><Code Type="Fragment" Language="cs"><![CDATA[' + dateien + ']]></Code></Task></UsingTask><Target Name="VorOffice" BeforeTargets="VisualStudioForApplicationsBuild"><Vor/></Target></Project>', encoding="utf-8")
    return [f"-p:CustomAfterMicrosoftCommonTargets={t}"]
import time
for name, mehr in (("Hosting daneben", kopie("*Applications.Hosting.dll")), ("alle daneben", kopie("*.dll")), ("vorher laden", laden()), ("nichts", [])):
    root = _vorlage(Path(tempfile.mkdtemp()) / "Mein Add-in")
    f = root / "Demo.csproj"
    t = f.read_text(encoding="utf-8-sig")
    f.write_text(t.replace("</Project>", f"<PropertyGroup><SignManifests>true</SignManifests><ManifestCertificateThumbprint>{d}</ManifestCertificateThumbprint></PropertyGroup></Project>"), encoding="utf-8-sig")
    out = tempfile.mkdtemp(); a = time.time()
    r = subprocess.run([*probe.befehl(str(exe), f, out), "-p:SignManifests=true", f"-p:ManifestCertificateThumbprint={d}", *mehr], capture_output=True, text=True, errors="replace", cwd=root)
    print("=====", name, r.returncode, round(time.time() - a), sorted(p.name for p in Path(out).iterdir()))
    print("\n".join(dict.fromkeys(re.sub(r"^.*?(\(\d+,\d+\))", r"\1", z.strip())[:300] for z in r.stdout.splitlines()))[:3000], flush=True)
