import argparse
import contextlib
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid

ASSETS = Path(__file__).resolve().parent.parent / "assets"
MIN_VERSION = (2026, 9, 9)
MIN_VERSION_TEXT = "2026.9.9"
VERSION_PATTERN = re.compile(r"(?<![\d.])(\d{4})\.(\d{1,2})\.(\d{1,2})(?![\d])")


def parse_version(text):
    """Return (year, month, day) from the first YYYY.M.D in text, or None."""
    match = VERSION_PATTERN.search(text or "")
    return tuple(int(part) for part in match.groups()) if match else None


def check_version(text, label, force=False):
    """OpenClaw MIN_VERSION_TEXT and newer is accepted; older/unparseable needs force."""
    version = parse_version(text)
    if version is None:
        if force:
            return None
        raise ValueError(f"Cannot parse {label} version (need YYYY.M.D); use --force to override")
    if version < MIN_VERSION and not force:
        raise ValueError(f"{label} {'.'.join(map(str, version))} is older than {MIN_VERSION_TEXT}; use --force to override")
    return ".".join(str(part) for part in version)


# (source, label, regex). Located by code content, tolerant of indentation.
# COMMON anchors exist in every supported layout; each profile adds its own.
COMMON_ANCHORS = [
    ("send", "send: node:crypto randomUUID import", r'import \{ randomUUID \} from "node:crypto";\n'),
    ("send", "send: ZALO_TEXT_LIMIT constant", r"const ZALO_TEXT_LIMIT = 2e3;"),
    ("send", "send: onDeliveryResult/transportOptions destructure", r"[ \t]*const \{ onDeliveryResult, \.\.\.transportOptions \} = options;\n"),
    ("monitor", "monitor: normalizedTo", r'[ \t]*const normalizedTo = (?:isGroup \? `zalouser:group:\$\{chatId\}` : `zalouser:\$\{chatId\}`|formatZalouserTarget\(isGroup \? "group" : "direct", chatId\));\n'),
]
# legacy profile: 2026.9.9 - 2026.10.x. sendZaloTextMessage returns {ok,errorCode,errorKind,receipt}.
LEGACY_ANCHORS = [
    ("monitor", "monitor: bodyForAgent: rawBody", r"[ \t]*bodyForAgent: rawBody,"),
    ("low", "low-level: node:crypto randomUUID import", r'import \{ randomUUID \} from "node:crypto";\n'),
    ("low", "low-level: error + createZalouserSendReceipt", r"[ \t]*error: formatErrorMessage\(error\),\n[ \t]*receipt: createZalouserSendReceipt\(\{\n[ \t]*messageId: textMessageId,"),
]
# modern profile: 2026.11.x. sendZaloTextMessage throws a stringified Error and returns {messageId, receipt}.
MODERN_ANCHORS = [
    ("monitor", "monitor: bodyForAgent shorthand property", r"[ \t]*bodyForAgent,\n"),
    ("low", "low-level: stringified send error throw", r'[ \t]*throw toStringifiedError\(formatErrorMessage\(error\) \|\| "Failed to send Zalouser message"\);\n'),
    ("send", "send: createAcceptedChannelDeliveryResult/createChannelPartialDeliveryError import", r"createAcceptedChannelDeliveryResult[^\n]*from \"openclaw/plugin-sdk/channel-inbound\";"),
]
PROFILES = {"legacy": LEGACY_ANCHORS, "modern": MODERN_ANCHORS}


def _missing(sources, anchors):
    return [label for name, label, pattern in anchors if len(re.findall(pattern, sources[name])) != 1]


def detect_profile(sources):
    """Return (profile, []) when the common anchors plus one profile's anchors match, else (None, missing-for-best-profile)."""
    common = _missing(sources, COMMON_ANCHORS)
    results = {name: _missing(sources, anchors) for name, anchors in PROFILES.items()}
    for name, missing in results.items():
        if not common and not missing:
            return name, []
    best = min(results.values(), key=len)
    return None, common + best


def missing_anchors(sources):
    return detect_profile(sources)[1]


class WatchdogBusy(RuntimeError):
    pass


RUNTIME = '''import json,os,pathlib,shutil,subprocess,sys,time
request=json.load(sys.stdin)
def real_gateway_pids():
 out=[]
 r=subprocess.run(["pgrep","-f","gateway run"],capture_output=True,text=True)
 for p in r.stdout.split():
  try:
   argv=[x for x in pathlib.Path("/proc/"+p+"/cmdline").read_bytes().decode(errors="replace").split("\\0") if x]
  except Exception:
   continue
  if len(argv)<3 or argv[-2:]!=["gateway","run"]:continue
  exe=os.path.basename(argv[0])
  if exe in ("sh","bash","dash","timeout","pgrep"):continue
  if not (exe.startswith("node") or exe.startswith("openclaw")):continue
  out.append(p)
 if out:
  return out
 r=subprocess.run(["pgrep","-f","^openclaw-gateway$"],capture_output=True,text=True)
 return [p for p in r.stdout.strip().splitlines() if p]
pid=None
for attempt in range(45):
 found=real_gateway_pids()
 if len(found)==1:pid=found[0];break
 if len(found)>1:raise SystemExit("Multiple Gateways: "+",".join(found))
 time.sleep(1)
if not pid:raise SystemExit("Gateway unavailable (no 'gateway run' or openclaw-gateway process)")
env=dict(os.environ)
for item in pathlib.Path("/proc/"+pid+"/environ").read_bytes().split(b"\\0"):
 if b"=" in item:
  key,value=item.split(b"=",1);env[key.decode()]=value.decode()
if request=="info":
 manager="unknown"
 cur=pid
 for hop in range(6):
  status=pathlib.Path("/proc/"+cur+"/status").read_text()
  parent=next(line.split()[1] for line in status.splitlines() if line.startswith("PPid:"))
  if parent in ("0",cur):break
  comm=pathlib.Path("/proc/"+parent+"/comm").read_text().strip()
  cmd=pathlib.Path("/proc/"+parent+"/cmdline").read_bytes().replace(b"\\0",b" ").decode(errors="replace")
  if comm=="supervisord":manager="supervisord";break
  if "openclaw-gateway-watchdog.sh" in cmd:manager="watchdog";break
  cur=parent
 argv=[x for x in pathlib.Path("/proc/"+pid+"/cmdline").read_bytes().decode(errors="replace").split("\\0") if x]
 core=None
 for token in argv:
  if token.endswith("openclaw.mjs"):core=pathlib.Path(token).resolve().parent/"dist"
 if core is None:core=pathlib.Path(shutil.which("openclaw",path=env.get("PATH"))).resolve().parent/"dist"
 print(json.dumps({"home":env.get("HOME"),"pid":int(pid),"manager":manager,"coreDist":str(core)}))
else:
 os.execvpe("timeout",["timeout","--kill-after=5s","60s","openclaw",*request],env)
'''


def command(arguments, *, input_text=None, check=True, timeout=150):
    result = subprocess.run(arguments, input=input_text, capture_output=True, text=True, timeout=timeout)
    if check and result.returncode:
        raise RuntimeError(f"Command failed: {' '.join(str(x) for x in arguments[:4])[:160]} (exit {result.returncode}): stderr={ (result.stderr or '').strip()[-600:] !r}")
    return result


def runtime(container, arguments, check=True):
    return command(["docker", "exec", "-i", container, "python3", "-c", RUNTIME], input_text=json.dumps(arguments), check=check)


def restart_gateway(container, manager, old_pid=None, member_home="/root"):
    if manager == "supervisord":
        command(["docker", "exec", container, "supervisorctl", "restart", "openclaw-gateway"])
        return
    if manager != "watchdog":
        raise RuntimeError(f"Cannot restart gateway with manager={manager}")
    # watchdog: TERM the launcher recorded in gateway.pid; the watchdog restarts it on its normal path
    pid_file = str(PurePosixPath(member_home) / ".openclaw/gateway.pid")
    command(["docker", "exec", container, "sh", "-c", "kill -TERM $(cat " + shlex.quote(pid_file) + ")"])
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        time.sleep(3)
        result = runtime(container, "info", check=False)
        if result.returncode == 0:
            try:
                if old_pid is None or json.loads(result.stdout)["pid"] != old_pid:
                    return
            except Exception:
                pass
    raise RuntimeError("Gateway did not come back after watchdog restart")


def doctor_snapshot(container):
    # plugins doctor can come back empty/rc=1 while the gateway is busy; retry for a non-empty report
    result = None
    for attempt in range(4):
        result = runtime(container, ["plugins", "doctor"], check=False)
        if result.stdout.strip() or result.returncode == 0:
            break
        time.sleep(10)
    return result


def digest(value):
    return hashlib.sha256(value).hexdigest()


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("Missing or ambiguous reviewed patch anchor")
    return source.replace(old, new, 1)


def regex_insert_after(source, pattern, addition):
    matches = list(re.finditer(pattern, source))
    if len(matches) != 1:
        raise ValueError("Missing or ambiguous patch anchor")
    return source[:matches[0].end()] + addition + source[matches[0].end():]


MODERN_DISPATCH = '''\tif (!transportOptions.mediaUrl) {
\t\tconst acceptedZaloResults = [];
\t\treturn sendGuardedText({
\t\t\tthreadId,
\t\t\ttext: transportOptions.textMode === "markdown" ? preparePlainZalouserText(text) : text,
\t\t\toptions: { ...transportOptions, textChunkLimit: transportOptions.textChunkLimit ?? ZALO_TEXT_LIMIT },
\t\t\tsend: async (guardThreadId, part, partOptions) => {
\t\t\t\ttry {
\t\t\t\t\tconst sent = await sendZaloTextMessage(guardThreadId, part, partOptions);
\t\t\t\t\tacceptedZaloResults.push(sent);
\t\t\t\t\tconst ids = (sent?.receipt?.platformMessageIds ?? (sent?.messageId ? [sent.messageId] : [])).filter((value) => typeof value === "string" && value.trim());
\t\t\t\t\treturn { ...sent, ok: true, receipt: { ...sent?.receipt, platformMessageIds: ids } };
\t\t\t\t} catch (error) {
\t\t\t\t\t// Conservative: retry only when the API itself rejected with an explicit nonzero numeric code.
\t\t\t\t\tconst textCode = /\\bcode\\s*[=:]\\s*(-?\\d{1,8})\\b/i.exec(String(error?.message ?? ""))?.[1];
\t\t\t\t\tconst errorCode = numericErrorCodeOf(error?.errorCode) ?? numericErrorCodeOf(textCode);
\t\t\t\t\tconst explicit = errorCode !== null && errorCode !== 0 && (error?.errorKind === "api_rejected" || (error?.errorKind === undefined && textCode !== undefined));
\t\t\t\t\treturn { ok: false, errorCode, errorKind: explicit ? "api_rejected" : "unknown", error: String(error?.message ?? error), receipt: { platformMessageIds: [] } };
\t\t\t\t}
\t\t\t},
\t\t\tonDeliveryResult,
\t\t\tcreateReceipt: (info) => ({ platformMessageIds: info.platformMessageIds, threadId: info.threadId, kind: info.kind }),
\t\t\tcreatePartialError: (error) => createChannelPartialDeliveryError(error, createAcceptedChannelDeliveryResult({ results: acceptedZaloResults }))
\t\t});
\t}
'''


def patch_modern(patched, imports):
    """Profile for layouts where the low-level sender throws stringified errors (2026.11.x)."""
    patched["send"] = replace_once(patched["send"], imports["send"], imports["send"] + 'import { numericErrorCode as numericErrorCodeOf } from ' + imports["send"].split(" from ", 1)[1])
    helper = '''const ZALO_TEXT_LIMIT = 2e3;
function preparePlainZalouserText(input) {
\treturn renderMarkdownWithAttributedRanges(parseSharedIR(input), {
\t\tstyleMap: {},
\t\trenderLink: (link, label) => link.href === label ? "" : ` (${link.href})`,
\t\ttrimEnd: false
\t}).text;
}'''
    patched["send"] = replace_once(patched["send"], "const ZALO_TEXT_LIMIT = 2e3;", helper)
    patched["send"] = regex_insert_after(patched["send"], r"[ \t]*const \{ onDeliveryResult, \.\.\.transportOptions \} = options;\n", MODERN_DISPATCH)
    patched["monitor"] = imports["monitor"] + patched["monitor"]
    patched["monitor"] = regex_insert_after(patched["monitor"], r'[ \t]*const normalizedTo = (?:isGroup \? `zalouser:group:\$\{chatId\}` : `zalouser:\$\{chatId\}`|formatZalouserTarget\(isGroup \? "group" : "direct", chatId\));\n', "\tconst textDeliveryContext = getTextDeliveryContext(chatId, { profile: account.profile, isGroup });\n")
    patched["monitor"] = re.sub(r"([ \t]*)bodyForAgent,\n", lambda m: m.group(1) + "bodyForAgent: textDeliveryContext ? `${bodyForAgent}\\n\\n${textDeliveryContext}` : bodyForAgent,\n", patched["monitor"], count=1)
    patched["low"] = imports["low"] + patched["low"]

    def low_replacement(m):
        i = m.group(1)
        return (f"{i}const stringifiedSendError = toStringifiedError(formatErrorMessage(error) || \"Failed to send Zalouser message\");\n"
                f"{i}stringifiedSendError.errorCode = numericErrorCode(error?.code);\n"
                f'{i}stringifiedSendError.errorKind = error?.name === "ZcaApiError" && numericErrorCode(error?.code) !== null && numericErrorCode(error?.code) !== 0 ? "api_rejected" : "unknown";\n'
                f"{i}throw stringifiedSendError;\n")
    patched["low"] = re.sub(r'([ \t]*)throw toStringifiedError\(formatErrorMessage\(error\) \|\| "Failed to send Zalouser message"\);\n', low_replacement, patched["low"], count=1)
    old_gap, new_gap = "const LISTENER_WATCHDOG_MAX_GAP_MS = 35e3;", "const LISTENER_WATCHDOG_MAX_GAP_MS = 180e3;"
    if old_gap in patched["low"]:
        patched["low"] = replace_once(patched["low"], old_gap, new_gap)
    elif patched["low"].count(new_gap) != 1:
        raise ValueError("Unreviewed watchdog setting")
    return patched


def patch_sources(sources, guard_path):
    imports = {
        "send": f'import {{ sendGuardedText }} from {json.dumps(guard_path)};\n',
        "monitor": f'import {{ getTextDeliveryContext }} from {json.dumps(guard_path)};\n',
        "low": f'import {{ numericErrorCode }} from {json.dumps(guard_path)};\n',
    }
    present = ["zalo-text-delivery-guard/guard.mjs" in source for source in sources.values()]
    if any(present):
        if not all(present) or any(imports[name] not in sources[name] for name in imports):
            raise ValueError("Partial or differently scoped guard installation; inspect manually")
        markers = {"send": "function preparePlainZalouserText(input)", "monitor": "bodyForAgent: textDeliveryContext ?", "low": 'error?.name === "ZcaApiError" && numericErrorCode'}
        if any(marker not in sources[name] for name, marker in markers.items()):
            raise ValueError("Unrecognized existing guard implementation")
        return dict(sources)
    profile, problems = detect_profile(sources)
    if problems:
        raise ValueError("Unsupported Zalo bundle layout (nothing was patched); anchors not found exactly once: " + "; ".join(problems))
    patched = dict(sources)
    patched["send"] = replace_once(patched["send"], 'import { randomUUID } from "node:crypto";\n', 'import { randomUUID } from "node:crypto";\n' + imports["send"])
    if profile == "modern":
        return patch_modern(patched, imports)
    helper = '''const ZALO_TEXT_LIMIT = 2e3;
function preparePlainZalouserText(input) {
\treturn renderMarkdownWithAttributedRanges(parseSharedIR(input), {
\t\tstyleMap: {},
\t\trenderLink: (link, label) => link.href === label ? "" : ` (${link.href})`,
\t\ttrimEnd: false
\t}).text;
}'''
    patched["send"] = replace_once(patched["send"], "const ZALO_TEXT_LIMIT = 2e3;", helper)
    anchor = "\tconst { onDeliveryResult, ...transportOptions } = options;\n"
    dispatch = '''\tif (!transportOptions.mediaUrl) return sendGuardedText({
\t\tthreadId,
\t\ttext: transportOptions.textMode === "markdown" ? preparePlainZalouserText(text) : text,
\t\toptions: transportOptions,
\t\tsend: sendZaloTextMessage,
\t\tonDeliveryResult,
\t\tcreateReceipt: createZalouserSendReceipt,
\t\tcreatePartialError: createChannelPartialDeliveryError
\t});
'''
    patched["send"] = regex_insert_after(patched["send"], r"[ \t]*const \{ onDeliveryResult, \.\.\.transportOptions \} = options;\n", dispatch)
    patched["monitor"] = imports["monitor"] + patched["monitor"]
    anchor = '\tconst normalizedTo = isGroup ? `zalouser:group:${chatId}` : `zalouser:${chatId}`;\n'
    patched["monitor"] = regex_insert_after(patched["monitor"], r'[ \t]*const normalizedTo = (?:isGroup \? `zalouser:group:\$\{chatId\}` : `zalouser:\$\{chatId\}`|formatZalouserTarget\(isGroup \? "group" : "direct", chatId\));\n', "\tconst textDeliveryContext = getTextDeliveryContext(chatId, { profile: account.profile, isGroup });\n")
    patched["monitor"] = re.sub(r"bodyForAgent: rawBody,", lambda m: "bodyForAgent: textDeliveryContext ? `${rawBody}\\n\\n${textDeliveryContext}` : rawBody,", patched["monitor"], count=1)
    patched["low"] = replace_once(patched["low"], 'import { randomUUID } from "node:crypto";\n', 'import { randomUUID } from "node:crypto";\n' + imports["low"])
    low_pattern = r"([ \t]*)error: formatErrorMessage\(error\),\n([ \t]*)receipt: createZalouserSendReceipt\(\{\n([ \t]*)messageId: textMessageId,"
    def low_replacement(m):
        i, r = m.group(1), m.group(2)
        return (f"{i}error: formatErrorMessage(error),\n{i}errorCode: numericErrorCode(error?.code),\n"
                f'{i}errorKind: error?.name === "ZcaApiError" && numericErrorCode(error?.code) !== null && numericErrorCode(error?.code) !== 0 ? "api_rejected" : "unknown",\n'
                f"{r}receipt: createZalouserSendReceipt({{\n{m.group(3)}messageId: textMessageId,")
    patched["low"] = re.sub(low_pattern, low_replacement, patched["low"], count=1)
    old_gap = "const LISTENER_WATCHDOG_MAX_GAP_MS = 35e3;"
    new_gap = "const LISTENER_WATCHDOG_MAX_GAP_MS = 180e3;"
    if old_gap in patched["low"]:
        patched["low"] = replace_once(patched["low"], old_gap, new_gap)
    elif patched["low"].count(new_gap) != 1:
        raise ValueError("Unreviewed watchdog setting")
    return patched


def acceptance_passed(output):
    """Return the pass count when every case ran: pass == tests, no fail/skip/cancel, at least 15 cases."""
    def count(name):
        match = re.search(r"(?:# |ℹ )" + name + r" (\d+)\b", output)
        return int(match.group(1)) if match else None
    tests, passed = count("tests"), count("pass")
    if tests is None or passed is None or tests < 15 or passed != tests:
        return None
    if any(count(name) not in (None, 0) for name in ("fail", "skipped", "cancelled", "todo")):
        return None
    return passed


def channel_health(output):
    lines = [line for line in output.splitlines() if line.startswith(("- Zalo Personal", "- Telegram"))]
    return {"zalo": any(line.startswith("- Zalo Personal") and re.search(r"(?:,|\s)running(?:,|\s)", line) and "works" in line for line in lines),
            "telegram": any(line.startswith("- Telegram") and re.search(r"(?:,|\s)running(?:,|\s)", line) and "works" in line for line in lines),
            "zalo_authentication_failed": any("not authenticated" in line or "Đăng nhập thất bại" in line for line in lines)}


def atomic_write(path, content, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(content)
    os.replace(temporary, path)


@contextlib.contextmanager
def member_locks(label):
    registry = Path("/root/Automation/watchdog/shared_self_healing/project_config.json")
    with contextlib.ExitStack() as stack:
        lock_paths = [f"/tmp/openclaw-zalo-text-{label}.lock"]
        if registry.exists():
            entries = json.loads(registry.read_text())
            entries = entries.get("projects", entries)
            lock_paths = sorted(set(lock_paths) | {value["lock_file"] for key, value in entries.items() if key.startswith(f"member_{label}_") and isinstance(value, dict) and value.get("lock_file")})
        for path in lock_paths:
            handle = stack.enter_context(open(path, "a"))
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise WatchdogBusy("Member watchdog is active; retry when idle") from error
        yield len(lock_paths)


def locate_bundle_files(setup):
    """Find the monitor, sender and low-level sender by code content (file hashes change per release)."""
    monitor_files = []
    for path in sorted(setup.glob("monitor-*.mjs")):
        text = path.read_text()
        if ("zalouser:group:" in text or "formatZalouserTarget(" in text) and re.search(r'import \{ n as sendMessageZalouser \} from "\./send-[^/]+\.mjs";', text):
            monitor_files.append(path)
    if len(monitor_files) != 1:
        raise ValueError("Native Zalo monitor is ambiguous or not found")
    monitor = monitor_files[0]
    sender_import = re.findall(r'import \{ n as sendMessageZalouser \} from "\./(send-[^/]+\.mjs)";', monitor.read_text())
    if len(sender_import) != 1:
        raise ValueError("Sender import anchor changed")
    sender = setup / sender_import[0]
    low_import = re.findall(r'import \{[^\n]*v as sendZaloTextMessage[^\n]*\} from "\./([^/]+\.mjs)";', sender.read_text())
    if len(low_import) != 1:
        raise ValueError("Low-level sender import anchor changed")
    return {"send": sender, "monitor": monitor, "low": setup / low_import[0]}


def execute(arguments):
    info = json.loads(runtime(arguments.container, "info").stdout)
    manager = info["manager"]
    in_container = bool(getattr(arguments, "in_container_data", False))
    if info["home"] != arguments.member_home or manager not in ("supervisord", "watchdog"):
        raise ValueError("Actual HOME or Gateway manager does not match supplied member (manager=%s)" % manager)
    if manager == "watchdog" and not in_container:
        raise ValueError("watchdog-managed member requires --in-container-data")
    inspected = json.loads(command(["docker", "inspect", arguments.container]).stdout)[0]
    mounts = inspected["Mounts"]
    if in_container:
        if any(mount["Destination"] == arguments.member_home or arguments.member_home.startswith(mount["Destination"].rstrip("/") + "/") for mount in mounts):
            raise ValueError("--in-container-data used but HOME is bind-mounted; use --member-data-dir")
        init_pid = int(inspected["State"]["Pid"])
        data = Path(f"/proc/{init_pid}/root" + arguments.member_home.rstrip("/"))
        resolve = lambda p: Path(os.path.normpath(str(p)))
        state = data / ".openclaw"
        if not (state / "openclaw.json").is_file():
            raise ValueError("container HOME does not contain active .openclaw")
    else:
        data = Path(arguments.member_data_dir).resolve()
        resolve = lambda p: p.resolve()
        state = data / ".openclaw"
        if not (state / "openclaw.json").is_file():
            raise ValueError("member-data-dir must directly contain active .openclaw")
        matches = [mount for mount in mounts if mount["Destination"] == arguments.member_home and Path(mount["Source"]).resolve() == data]
        if len(matches) != 1:
            raise ValueError("Supplied member directory does not match the active HOME Docker mount")
    config_hash = digest((state / "openclaw.json").read_bytes())
    version = runtime(arguments.container, ["--version"]).stdout
    inspection = runtime(arguments.container, ["plugins", "inspect", "zalouser"]).stdout
    core_version = check_version(version, "OpenClaw core", getattr(arguments, "force", False))
    plugin_line = re.search(r"^Version:\s*(.*)$", inspection, re.MULTILINE)
    plugin_version = check_version(plugin_line.group(1) if plugin_line else "", "zalouser plugin", getattr(arguments, "force", False))
    if "Status: enabled" not in inspection:
        raise ValueError("zalouser plugin is not enabled")
    detected_version = core_version or plugin_version or "unknown"
    source = re.findall(r"^Source: (.*?/dist/index\.js)$", inspection, re.MULTILINE)
    if len(source) != 1:
        raise ValueError("Active Zalo source is ambiguous")
    entry = source[0].replace("~/", arguments.member_home.rstrip("/") + "/", 1)
    home = PurePosixPath(arguments.member_home)
    relative = PurePosixPath(entry).relative_to(home)
    host_entry = data / str(relative)
    resolve(host_entry).relative_to(data)
    setup = host_entry.parent / ".setup"
    files = locate_bundle_files(setup)
    for path in files.values():
        if not path.is_file() or resolve(path).parent != resolve(setup):
            raise ValueError("Bundle path escaped the active setup directory")
    original = {name: path.read_text() for name, path in files.items()}
    tool_home = str(home / ".openclaw/tools/zalo-text-delivery-guard")
    tool_host = state / "tools/zalo-text-delivery-guard"
    patched = patch_sources(original, tool_home + "/guard.mjs")
    baseline = channel_health(runtime(arguments.container, ["channels", "status", "--probe"]).stdout)
    runtime(arguments.container, ["config", "validate"])
    doctor = doctor_snapshot(arguments.container)
    if digest((state / "openclaw.json").read_bytes()) != config_hash:
        raise RuntimeError("Config changed during preflight")
    helper = (ASSETS / "guard.mjs").read_bytes()
    if (tool_host / "guard.mjs").exists() and (tool_host / "guard.mjs").read_bytes() != helper:
        if not getattr(arguments, "replace_stale_guard", False) or any("zalo-text-delivery-guard/guard.mjs" in text for text in original.values()):
            raise ValueError("Different existing delivery guard payload; review before overwriting")
    changed = any(original[name] != patched[name] for name in files) or not (tool_host / "guard.mjs").exists()
    manifest = {"schema": 1, "version": detected_version, "pluginVersion": plugin_version, "pluginSetup": str(PurePosixPath(entry).parent / ".setup"), "coreDist": info["coreDist"], "files": {name: path.name for name, path in files.items()},
                "sources": {name: str(PurePosixPath(entry).parent / ".setup" / path.name) for name, path in files.items()}, "guardHash": digest(helper), "bundleHashes": {name: digest(patched[name].encode()) for name in files}}
    report = {"member": arguments.member_label, "container": arguments.container, "mode": "apply" if arguments.apply else "dry-run", "code_change": changed, "version": detected_version, "plugin_version": plugin_version, "min_supported": MIN_VERSION_TEXT, "baseline": baseline, "preexisting_doctor_diagnostic": doctor.returncode != 0}
    if not arguments.apply:
        print(json.dumps(report))
        return
    backup = Path("/root/_Backups") / f"{arguments.member_label}-zalo-text-{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    backup.mkdir(mode=0o700)
    for name, path in files.items():
        atomic_write(backup / (name + ".mjs"), path.read_bytes(), 0o600)
    atomic_write(backup / "openclaw.json", (state / "openclaw.json").read_bytes(), 0o600)
    for label, database in [("state", state / "state/openclaw.sqlite"), ("main-agent", state / "agents/main/agent/openclaw-agent.sqlite")]:
        if database.exists():
            with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as source_db, sqlite3.connect(str(backup / (label + ".sqlite"))) as target_db:
                source_db.backup(target_db)
            os.chmod(backup / (label + ".sqlite"), 0o600)
    if tool_host.exists():
        shutil.copytree(tool_host, backup / "previous-tools")
    atomic_write(backup / "manifest.json", json.dumps(manifest, indent=2).encode(), 0o600)
    report["backup"] = str(backup)
    temporary = "/tmp/zalo-text-delivery-guard-" + uuid.uuid4().hex
    mutated = False
    try:
        with tempfile.TemporaryDirectory(prefix="zalo-text-guard-") as directory:
            staged = Path(directory)
            for name, path in files.items():
                atomic_write(staged / path.name, patched[name].encode())
            for asset in ["guard.mjs", "test_guard.mjs"]:
                shutil.copy2(ASSETS / asset, staged / asset)
            candidate = {**manifest, "sources": {name: temporary + "/" + path.name for name, path in files.items()}}
            atomic_write(staged / "deployment.json", json.dumps(candidate).encode())
            command(["docker", "exec", arguments.container, "mkdir", "-m", "700", "-p", temporary])
            command(["docker", "cp", str(staged) + "/.", arguments.container + ":" + temporary])
            for name in [path.name for path in files.values()] + ["guard.mjs", "test_guard.mjs"]:
                command(["docker", "exec", arguments.container, "node", "--check", temporary + "/" + name])
            tests = command(["docker", "exec", arguments.container, "node", "--experimental-vm-modules", "--test", temporary + "/test_guard.mjs"], check=False)
            if tests.returncode:
                print(tests.stdout[-6000:], file=sys.stderr)
                print(tests.stderr[-1000:], file=sys.stderr)
                raise RuntimeError("Staged offline acceptance suite failed; active bundles not modified")
            passed = acceptance_passed(tests.stdout)
            if passed is None:
                raise RuntimeError("Offline acceptance suite did not run every case (failures, skips or too few passes)")
        for name, path in files.items():
            if path.read_text() != original[name]:
                raise RuntimeError("Bundle changed during staging; refusing overwrite")
        mutated = True
        for asset in ["guard.mjs", "test_guard.mjs"]:
            atomic_write(tool_host / asset, (ASSETS / asset).read_bytes())
        atomic_write(tool_host / "deployment.json", json.dumps(manifest, indent=2).encode())
        for name, path in files.items():
            if original[name] != patched[name]:
                atomic_write(path, patched[name].encode(), path.stat().st_mode & 0o777)
        if changed:
            restart_gateway(arguments.container, manager, info["pid"], arguments.member_home)
        validated = None
        for attempt in range(80):  # wait out startup migrations / sqlite maintenance before the CLI can read state
            validated = runtime(arguments.container, ["config", "validate"], check=False)
            if validated.returncode == 0:
                break
            time.sleep(8)
        else:
            raise RuntimeError("config validate never succeeded after restart")
        after = None
        for attempt in range(45):
            probe = runtime(arguments.container, ["channels", "status", "--probe"], check=False)
            after = channel_health(probe.stdout)
            if probe.returncode == 0 and not any(baseline[name] and not after[name] for name in ["zalo", "telegram"]):
                break
            time.sleep(8)
        else:
            raise RuntimeError("Previously healthy channel regressed after reload")
        after_doctor = doctor_snapshot(arguments.container)
        new_lines = sorted(set(l.strip() for l in after_doctor.stdout.splitlines() if l.strip()) - set(l.strip() for l in doctor.stdout.splitlines() if l.strip()))
        if after_doctor.returncode and (not doctor.returncode or new_lines):
            raise RuntimeError("New plugin validation diagnostic: " + " | ".join(new_lines)[:600])
        final_info = json.loads(runtime(arguments.container, "info").stdout)
        if final_info["manager"] != manager or digest((state / "openclaw.json").read_bytes()) != config_hash:
            raise RuntimeError("Gateway ownership or config changed")
        report.update({"offline_tests_passed": passed, "config_unchanged": True, "after": after, "gateway_pid": final_info["pid"], "restarted": changed})
        atomic_write(backup / "result.json", json.dumps(report, indent=2).encode(), 0o600)
        print(json.dumps(report))
    except Exception:
        if mutated:
            if manager == "supervisord":
                command(["docker", "exec", arguments.container, "supervisorctl", "stop", "openclaw-gateway"], check=False)
            for name, path in files.items():
                atomic_write(path, (backup / (name + ".mjs")).read_bytes(), path.stat().st_mode & 0o777)
            if (backup / "previous-tools").exists():
                for path in (backup / "previous-tools").rglob("*"):
                    if path.is_file():
                        atomic_write(tool_host / path.relative_to(backup / "previous-tools"), path.read_bytes(), path.stat().st_mode & 0o777)
            if manager == "supervisord":
                command(["docker", "exec", arguments.container, "supervisorctl", "start", "openclaw-gateway"])
            else:
                restart_gateway(arguments.container, manager, None, arguments.member_home)
        print(json.dumps({"member": arguments.member_label, "backup": str(backup), "rolled_back": mutated}), file=sys.stderr)
        raise
    finally:
        command(["docker", "exec", arguments.container, "rm", "-rf", temporary], check=False)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--container", required=True)
    parser.add_argument("--member-data-dir", default="", help="host path of the bind-mounted HOME; required unless --in-container-data")
    parser.add_argument("--member-home", required=True)
    parser.add_argument("--member-label", required=True)
    parser.add_argument("--lock-wait-seconds", type=int, default=180)
    parser.add_argument("--force", action="store_true", help="allow OpenClaw/plugin older than 2026.9.9 or unparseable version (anchors are still required)")
    parser.add_argument("--in-container-data", action="store_true", help="HOME is not a bind mount: operate on it through /proc/<container-init>/root (watchdog-managed members)")
    parser.add_argument("--replace-stale-guard", action="store_true", help="reviewed: overwrite an old guard.mjs in tools/ only when no live bundle imports it")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    arguments = parser.parse_args()
    if arguments.in_container_data:
        if arguments.member_data_dir:
            parser.error("use either --member-data-dir or --in-container-data, not both")
    elif not arguments.member_data_dir:
        parser.error("--member-data-dir is required unless --in-container-data is set")
    if not re.fullmatch(r"[a-z0-9_-]+", arguments.member_label):
        parser.error("Invalid member label")
    if arguments.container != "user-" + arguments.member_label:
        parser.error("Container must match user-<member-label> so watchdog locks target the same member")
    if arguments.lock_wait_seconds < 0 or arguments.lock_wait_seconds > 600:
        parser.error("Lock wait must be between 0 and 600 seconds")
    if arguments.apply:
        deadline = time.monotonic() + arguments.lock_wait_seconds
        while True:
            try:
                with member_locks(arguments.member_label):
                    execute(arguments)
                break
            except WatchdogBusy:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(3)
    else:
        execute(arguments)


if __name__ == "__main__":
    main()
