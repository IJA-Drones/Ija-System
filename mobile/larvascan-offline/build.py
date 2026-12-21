"""Build a signed, internal APK without Android Studio. Python 3.11+, JDK 17, SDK 35."""
import hashlib
from worker_logic import worker
from portable_model import dynamic_yunet, portable
from training.weights import tuned
import json
import os
import secrets
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src/main"
MODELS = ROOT.parents[1] / "app/resources/larvascan/models"
CACHE = Path(os.getenv("LS_CACHE", ROOT / ".local"))
CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
SDK = Path(os.environ["ANDROID_SDK_ROOT"])
BT = Path(os.getenv("BT", SDK / "build-tools/35.0.0"))
ANDROID = SDK / "platforms/android-35/android.jar"
OUT = Path(os.getenv("LS_OUTPUT", ROOT / "build"))
OUT.mkdir(exist_ok=True,parents=True)
WITH_OS = os.getenv("LS_OS_CLIPS") == "1"
DEST = OUT / ("IJA-Drones-DJI-0.9.31-OS.apk" if WITH_OS else "IJA-Drones-DJI-0.9.31.apk")
# Allow only the three reviewed, short, silent excerpts in the explicit bench variant.
CLIPS = {
    "os-5237.mp4": "3dfef8b8e4c6d8adfbbe164e6fc016d1bf2a6312a3035e81aab52511ea772c78",
    "os-6604.mp4": "e1184194fa2993b28d91ac6b7851801d38abd6d355ed981e0375606c6d8cb5fc",
    "os-6920.mp4": "e251b3ed6d3c393875be81a61fca1b7c459eda9d5d1144610625277f3f337ff6",
} if WITH_OS else {}
GOOGLE = "https://dl.google.com/dl/android/maven2/com/android/tools/"
ORT = "https://repo.maven.apache.org/maven2/com/microsoft/onnxruntime/onnxruntime-android/1.20.0/onnxruntime-android-1.20.0.aar"


def dep(name, url, sha):
    target = CACHE / name
    if not target.is_file():
        with urllib.request.urlopen(url, timeout=100) as reader:
            buf = reader.read()
        if hashlib.sha256(buf).hexdigest() != sha:
            raise ValueError(name)
        target.write_bytes(buf)
    if hashlib.sha256(target.read_bytes()).hexdigest() != sha:
        raise ValueError("Dependência alterada: " + name)
    return target


def run(*args):
    subprocess.run(list(map(str, args)), check=True)


def sign(apk):
    # Key for bench builds only. It is generated locally and excluded from Git.
    keys = ROOT / ".local"
    keys.mkdir(mode=0o700, exist_ok=True)
    keystore = keys / "bancada.p12"
    password = keys / "senha"
    if not keystore.exists():
        password.write_text(secrets.token_hex(24),encoding="ascii")
        password.chmod(0o600)
        run("keytool", "-genkeypair", "-storetype", "PKCS12", "-keystore", keystore,
            "-storepass:file", password, "-keyalg", "RSA", "-keysize", "2048",
            "-validity", "3650", "-alias", "teste", "-dname", "CN=LarvaScan - Teste local")
        keystore.chmod(0o600)
    run(BT / "apksigner", "sign", "--ks", keystore, "--ks-pass", "file:"+str(password),
        "--v1-signing-enabled", "true", "--v2-signing-enabled", "true",
        "--v4-signing-enabled", "false", "--out", DEST, apk)
    run(BT / "apksigner", "verify", "--verbose", "--min-sdk-version", "21", DEST)
    run(BT / "zipalign", "-c", "4", DEST)


def vehicle_assets():
    brand = CACHE / "carros-modelo.onnx"
    if not brand.is_file():
        from training.compact_cars import compact
        base = dep("resnet50_cars_enhanced.onnx",
            "https://huggingface.co/zededa/resnet50-cars/resolve/f9c0525ba686311fc344038eece4c65b2069cf21/resnet50_cars_enhanced.onnx",
            "242ae51f5e3168d196df19808aa4feb9f47699f5cd0d7070a056af77f8680815")
        compact(base, brand)
    if hashlib.sha256(brand.read_bytes()).hexdigest() != "9033e31980988f2d73aa5889281206acf7720bffaff2ba30c8e0cfb0ed8615c0":
        raise ValueError("Classificador compacto diferente do avaliado")
    catalog = SRC / "assets/veiculos/catalogo.txt"
    aerial = SRC / "assets/veiculos/aereo.onnx"
    if hashlib.sha256(aerial.read_bytes()).hexdigest() != "24974df627b07fdfc5fbbfed448b407dcbf177878192e07f9744071ecb0ca9b2":
        raise ValueError("Detector aéreo diferente do avaliado")
    if hashlib.sha256(catalog.read_bytes()).hexdigest() != "0281da9f66203d83553629eeaec13a42900bc4b361eab2364537506d70e03d22":
        raise ValueError("Catálogo de veículos diferente do avaliado")
    return {
        "aereo.onnx": aerial,
        "catalogo.txt": catalog,
        "marca.onnx": brand,
        "placa.onnx": dep("plate256.onnx",
            "https://github.com/ankandrew/open-image-models/releases/download/assets/yolo-v9-t-256-license-plates-end2end.onnx",
            "938a34ce868da69432fd5a872f24337b86e3dc8753426e16ae18163f615c2a2c"),
        "leitor.onnx": dep("cct_xs_v1_global.onnx",
            "https://github.com/ankandrew/fast-plate-ocr/releases/download/arg-plates/cct_xs_v1_global.onnx",
            "c1ae2ae031b10f8ab7ed6e3cdaf8d9c753477e299dbad3579c8f705a7d882134"),
    }


def build(tmp):
    vehicles = vehicle_assets()
    aerial_people = SRC / "assets/pessoas-aereo.onnx"
    if hashlib.sha256(aerial_people.read_bytes()).hexdigest() != "f25d1f230508f71830dc2ec7b5782a680aa1f1761ad79d7f66840ea837c6015c":
        raise ValueError("Ajuste aéreo de pessoas diferente do avaliado")
    vertical_people = SRC / "assets/pessoas-vertical.onnx"
    if hashlib.sha256(vertical_people.read_bytes()).hexdigest() != "783b7f0db78d0b32255180e39a92b5d9cfa081fc1f0da54138d793d65eb286b3":
        raise ValueError("Ajuste vertical de pessoas diferente do avaliado")
    faces = dep("rostos.onnx",
        "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4")
    sface = dep("sface.onnx",
        "https://media.githubusercontent.com/media/opencv/opencv_zoo/088c3571ec70df15100a5e4c26894d95951e92e9/models/face_recognition_sface/face_recognition_sface_2021dec_int8.onnx",
        "2b0e941e6f16cc048c20aee0c8e31f569118f65d702914540f7bfdc14048d78a")
    people = dep("pessoas.onnx",
        "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/object_detection_nanodet/object_detection_nanodet_2022nov.onnx",
        "4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186")
    aar = dep("runtime.aar", ORT, "07a8f71ef890afed8c6087a56220e6d558a492804276ee2dd7cb7f6262242027")
    library = dep("desugar.jar", GOOGLE+"desugar_jdk_libs/2.1.4/desugar_jdk_libs-2.1.4.jar",
                  "d7604feeef3a771d5d616b68fcc2c42f516243311ea286cfd41e1962829a6d28")
    config = dep("desugarconf.jar", GOOGLE+"desugar_jdk_libs_configuration/2.1.4/desugar_jdk_libs_configuration-2.1.4.jar",
                 "5d770c1ba225c2cdf09086bf662954ae765ee481f901b02cd7b1dc3c8077c3f4")
    spec = tmp / "desugar.json"
    spec.write_bytes(zipfile.ZipFile(config).read("META-INF/desugar/d8/desugar.json"))
    cv = dep("opencv.aar", "https://repo.maven.apache.org/maven2/org/opencv/opencv/4.10.0/opencv-4.10.0.aar",
             "eb2bdae229c761769d459bd42c991bdcecb4da04f7b54dcb2aa9e2cb1dc68ec0")
    quick = dep("quickjs.aar","https://repo.maven.apache.org/maven2/app/cash/quickjs/quickjs-android/0.9.2/quickjs-android-0.9.2.aar",
             "b20a0addc8dd091b22f16c730000204030734231678d2b88538be0ac579510e2")
    support=[]
    for source in (cv,quick):
        jar=tmp/(source.stem+".jar")
        jar.write_bytes(zipfile.ZipFile(source).read("classes.jar"))
        support.append(jar)
    classes = tmp / "classes.jar"
    classes.write_bytes(zipfile.ZipFile(aar).read("classes.jar"))
    for folder in ["gen", "jvm", "dex", "l8"]:
        (tmp/folder).mkdir()
    run(BT/"aapt2", "compile", "--dir", SRC/"res", "-o", tmp/"res.zip")
    run(BT/"aapt2", "link", "-I", ANDROID, "--manifest", SRC/"AndroidManifest.xml",
        "--java", tmp/"gen", "-o", tmp/"base.apk", tmp/"res.zip")
    run("javac", "--release", "8", "-encoding", "UTF-8", "-cp", os.pathsep.join(map(str,[classes,ANDROID,*support])),
        "-d", tmp/"jvm", *(SRC/"java").rglob("*.java"), *(tmp/"gen").rglob("*.java"))
    run("jar", "cf", tmp/"app.jar", "-C", tmp/"jvm", ".")
    options = ["--release", "--min-api", "21", "--lib", ANDROID, "--desugared-lib",spec]
    run(BT/"d8", *options, "--output",tmp/"dex", tmp/"app.jar",classes,*support)
    run("java", "-cp",BT/"lib/d8.jar","com.android.tools.r8.L8", *options, "--output",tmp/"l8",library,config)
    active = json.loads((MODELS/"current.json").read_text())
    if WITH_OS:
        ref = ROOT / ".local/empresa-096/frota.bin"
        if hashlib.sha256(ref.read_bytes()).hexdigest() != "b107f1636671e399af3a8f0345482970c025ccbd88df7988e5595111447b9f1c":
            raise ValueError("Perfil do veículo de teste diferente do validado")
        vehicles["frota.bin"] = ref
    files = [
        ("areas", "versao", "areas"), ("larvas", "versao", "larvas"),
        ("aproximacao", "versaoAproximacao", "areas"), ("agua-rasa", "versaoAguaRasa", "areas")]
    with zipfile.ZipFile(tmp/"base.apk","a",zipfile.ZIP_DEFLATED) as apk, zipfile.ZipFile(aar) as runtime:
        for filename, expected in CLIPS.items():
            data = (ROOT / ".local/os-bancada" / filename).read_bytes()
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError(f"Trecho de OS não conferido: {filename}")
            # AssetManager.openFd needs an uncompressed entry.
            apk.writestr("assets/os/" + filename, data, compress_type=zipfile.ZIP_STORED)
        if WITH_OS:
            # Two unannotated source frames. No predictions are packaged in the APK.
            for stage, frame in (("agua", 48), ("larvas", 192)):
                image = subprocess.check_output([
                    os.environ.get("LS_FFMPEG", "ffmpeg"), "-nostdin", "-loglevel", "error",
                    "-i", "pipe:0", "-vf", f"select=eq(n\\,{frame})", "-frames:v", "1",
                    "-pix_fmt", "rgb24", "-c:v", "png", "-f", "image2pipe", "pipe:1",
                ], input=apk.read("assets/os/os-5237.mp4"))
                assert image[:8] == b"\x89PNG\r\n\x1a\n"
                apk.writestr("assets/verificacao/" + stage + ".png", image)
        apk.writestr("assets/ija-worker.js",worker(MODELS.parent/"detector-worker.js",active).encode("utf-8"))
        version=MODELS/"versoes"/active["versao"]
        larvae=tuned(version/"larvas.onnx","larvas")
        trained_people=tuned(people,"pessoas")
        adapted=portable(larvae,(version/"areas.onnx").read_bytes())
        apk.writestr("assets/larvas-cv.onnx",adapted)
        for archive,natives in ((cv,["libc++_shared.so","libopencv_java4.so"]),(quick,["libquickjs.so"])):
            with zipfile.ZipFile(archive) as source:
                for abi in ["armeabi-v7a","arm64-v8a"]:
                    for so in natives:
                        apk.writestr(f"lib/{abi}/{so}",source.read(f"jni/{abi}/{so}"))
        apk.write(tmp/"dex/classes.dex","classes.dex")
        apk.write(tmp/"l8/classes.dex","classes2.dex")
        for name, path in vehicles.items():
            apk.write(path, "assets/veiculos/" + name)
        apk.writestr("assets/pessoas.onnx",trained_people)
        apk.write(aerial_people, "assets/pessoas-aereo.onnx")
        apk.write(vertical_people, "assets/pessoas-vertical.onnx")
        face_model=dynamic_yunet(faces.read_bytes())
        apk.writestr("assets/rostos.onnx",face_model)
        apk.write(sface,"assets/sface.onnx")
        for abi in ["arm64-v8a","armeabi-v7a"]:
            for so in ["libonnxruntime.so","libonnxruntime4j_jni.so"]:
                apk.writestr(f"lib/{abi}/{so}",runtime.read(f"jni/{abi}/{so}"))
        for note in sorted((SRC/"assets/licencas").glob("*.txt")):
            apk.write(note,note.relative_to(SRC).as_posix())
        for name,key,model in files:
            if name=="larvas":
                apk.writestr("assets/larvas.onnx",larvae)
            else:
                apk.write(MODELS/"versoes"/active[key]/(model+".onnx"),"assets/"+name+".onnx")
        active["ajusteOffline"]="0.9.4"
        apk.writestr("assets/modelos.properties","".join(f"{k}={v}\n" for k,v in active.items()))
    run(BT/"zipalign","-f","4",tmp/"base.apk",tmp/"aligned.apk")
    sign(tmp/"aligned.apk")
    with zipfile.ZipFile(DEST) as apk:
        assert apk.testzip() is None
        videos = {f for f in apk.namelist() if f.lower().endswith((".mp4",".mov",".jpg",".webm",".avi"))}
        assert videos == {"assets/os/"+f for f in CLIPS}
        for name in videos:
            assert apk.getinfo(name).compress_type == zipfile.ZIP_STORED
            assert hashlib.sha256(apk.read(name)).hexdigest() == CLIPS[Path(name).name]
        for name, path in vehicles.items():
            assert apk.read("assets/veiculos/" + name) == path.read_bytes()
        assert apk.read("assets/pessoas.onnx")==trained_people
        assert apk.read("assets/pessoas-aereo.onnx")==aerial_people.read_bytes()
        assert apk.read("assets/pessoas-vertical.onnx")==vertical_people.read_bytes()
        assert apk.read("assets/larvas-cv.onnx")==adapted
        assert apk.read("assets/rostos.onnx")==face_model
        assert apk.read("assets/sface.onnx")==sface.read_bytes()
        for name,key,model in files:
            expected=larvae if name=="larvas" else (MODELS/"versoes"/active[key]/(model+".onnx")).read_bytes()
            assert apk.read("assets/"+name+".onnx")==expected
    permissions=subprocess.check_output([BT/"aapt","dump","permissions",DEST],text=True)
    assert all("android.permission." + p in permissions for p in ("INTERNET", "ACCESS_NETWORK_STATE"))
    assert not any(word in permissions for word in ["RECORD_AUDIO","CAMERA","LOCATION","READ_EXTERNAL_STORAGE"])
    print(permissions)
    print(DEST, hashlib.sha256(DEST.read_bytes()).hexdigest())


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="ls-apk-") as temp:
        build(Path(temp))
