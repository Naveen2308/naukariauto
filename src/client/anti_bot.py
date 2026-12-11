import base64
import os
import subprocess
import tempfile
import time
from pathlib import Path

from Crypto.PublicKey import RSA
from Crypto.Cipher import PKCS1_v1_5

from src.config.constants import NKPARAM_PUBLIC_KEY

_cipher = None

NODE_BRIDGE_DIR = Path(__file__).parent.parent.parent / "node_bridge"

_VID_APP_ID = "105"
_VID_PUBLIC_KEY = (
    "MFwwDQYJKoZIhvcNAQEBBQADSwAwSAJBALbx2oNW1OsL+zv+GK4Ed70m4gr6sBjp"
    "zj1PCmLAYs3dQph0IS/DFWXMDN//CyC46DgSJZJZdaxT0xskFBIKNSMCAwEAAQ=="
)

_DRIVER_TEMPLATE = r"""
'use strict';
const fs = require('fs');

global.window = global;
global.self   = global;
global.document = {{ cookie: '' }};
try {{
    global.navigator = {{ userAgent: 'Mozilla/5.0' }};
}} catch(e) {{
    Object.defineProperty(global, 'navigator', {{
        value: {{ userAgent: 'Mozilla/5.0' }},
        writable: true, configurable: true
    }});
}}
try {{
    global.location = {{ href: 'https://www.naukri.com/nlogin/login' }};
}} catch(e) {{
    Object.defineProperty(global, 'location', {{
        value: {{ href: 'https://www.naukri.com/nlogin/login', pathname: '/nlogin/login' }},
        writable: true, configurable: true
    }});
}}
global.requirejs = function(d, cb, eb) {{ if (eb) eb(new Error('no requirejs')); }};
global.requirejs.config = function(){{}};

const sdkCode = fs.readFileSync({sdk_path!r}, 'utf8');
eval(sdkCode);

const shield = global.window.BotGuardSDK.createRequestShield({{
    appId:     {app_id!r},
    publicKey: {public_key!r},
    logger:    {{ log: function(){{}} }}
}});

shield.getDynamicToken({action!r}).then(function(vid) {{
    process.stdout.write(vid + '\n');
}}).catch(function(e) {{
    process.stderr.write('error: ' + e.message + '\n');
    process.exit(1);
}});
"""


def _get_cipher():
    global _cipher
    if _cipher is not None:
        return _cipher

    key = RSA.import_key(NKPARAM_PUBLIC_KEY)
    _cipher = PKCS1_v1_5.new(key)
    return _cipher


def generate_nkparam(page_type: str = "srp") -> str:
    timestamp = int(time.time() * 1000)
    plaintext = f"v0|{timestamp}|121_{page_type}"
    cipher = _get_cipher()
    encrypted = cipher.encrypt(plaintext.encode())
    return base64.b64encode(encrypted).decode()


def generate_vid(action: str = "nlogin-login") -> str | None:
    sdk_path = NODE_BRIDGE_DIR / "botguardSdk_v1.min.js"
    if not sdk_path.exists():
        return None

    sdk_path_js = str(sdk_path.resolve()).replace("\\", "/")
    driver = _DRIVER_TEMPLATE.format(
        sdk_path=sdk_path_js,
        app_id=_VID_APP_ID,
        public_key=_VID_PUBLIC_KEY,
        action=action,
    )

    tmp = None
    try:
        tmp = tempfile.NamedTemporaryFile(
            suffix=".js", delete=False, mode="w", encoding="utf-8"
        )
        tmp.write(driver)
        tmp.close()

        node_path = _find_node()
        result = subprocess.run(
            [node_path, tmp.name],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0 or not result.stdout.strip():
            return None
        return result.stdout.strip()
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return None
    finally:
        if tmp:
            Path(tmp.name).unlink(missing_ok=True)


def _find_node() -> str:
    for path in [
        "node",
        r"C:\Program Files\nodejs\node.exe",
        r"C:\Program Files (x86)\nodejs\node.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\nodejs\node.exe"),
    ]:
        try:
            result = subprocess.run(
                [path, "--version"], capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                return path
        except (FileNotFoundError, OSError):
            continue
    raise FileNotFoundError("Node.js not found")
