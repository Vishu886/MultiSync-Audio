"""Native Windows CoreAudio, WASAPI device mapping, and Bluetooth PnP helpers."""

from __future__ import annotations

import ctypes
import re
import subprocess
import warnings
from ctypes import wintypes
from typing import Dict, List, Optional, Tuple

import comtypes
from comtypes import CLSCTX_ALL, COMMETHOD, GUID, HRESULT, IUnknown
import pyaudiowpatch as pyaudio
from pycaw.constants import CLSID_MMDeviceEnumerator
from pycaw.pycaw import (
    DEVICE_STATE,
    EDataFlow,
    ERole,
    IAudioEndpointVolume,
    IMMDeviceEnumerator,
)

from multisync.models import AudioDeviceInfo, DeviceTransport

# CoreAudio property keys
_FMT_DEVPKEY_BT_MAC_RE = re.compile(r"([0-9A-Fa-f]{12})(?:_C\d+)?$")

_VIRTUAL_KEYWORDS = (
    "steam streaming",
    "vb-audio",
    "cable input",
    "voicemeeter",
    "virtual",
    "scream",
    "droidcam",
    "voicemod",
)

_FORM_FACTORS = {
    0: "Remote / Unknown",
    1: "Speakers",
    2: "Line Level",
    3: "Headphones",
    4: "Microphone",
    5: "Headset",
    6: "Handset",
    7: "Digital Passthrough",
    8: "SPDIF",
    9: "Display / HDMI",
    10: "Unknown",
}


class _IPolicyConfig(IUnknown):
    _iid_ = GUID("{f8679f50-850a-41cf-9c72-430f290290c8}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetMixFormat", (["in"], ctypes.c_wchar_p, "pwstrDeviceId"), (["out"], ctypes.c_void_p, "ppFormat")),
        COMMETHOD([], HRESULT, "GetDeviceFormat", (["in"], ctypes.c_wchar_p, "pwstrDeviceId"), (["in"], ctypes.c_int, "bDefault"), (["out"], ctypes.c_void_p, "ppFormat")),
        COMMETHOD([], HRESULT, "ResetDeviceFormat", (["in"], ctypes.c_wchar_p, "pwstrDeviceId")),
        COMMETHOD([], HRESULT, "SetDeviceFormat", (["in"], ctypes.c_wchar_p, "pwstrDeviceId"), (["in"], ctypes.c_void_p, "pEndpointFormat"), (["in"], ctypes.c_void_p, "pMixFormat")),
        COMMETHOD([], HRESULT, "GetProcessingPeriod", (["in"], ctypes.c_wchar_p, "pwstrDeviceId"), (["in"], ctypes.c_int, "bDefault"), (["out"], ctypes.c_void_p, "pmftDefaultPeriod"), (["out"], ctypes.c_void_p, "pmftMinimumPeriod")),
        COMMETHOD([], HRESULT, "SetProcessingPeriod", (["in"], ctypes.c_wchar_p, "pwstrDeviceId"), (["in"], ctypes.c_void_p, "pmftPeriod")),
        COMMETHOD([], HRESULT, "GetShareMode", (["in"], ctypes.c_wchar_p, "pwstrDeviceId"), (["out"], ctypes.c_void_p, "pMode")),
        COMMETHOD([], HRESULT, "SetShareMode", (["in"], ctypes.c_wchar_p, "pwstrDeviceId"), (["in"], ctypes.c_void_p, "pMode")),
        COMMETHOD([], HRESULT, "GetPropertyValue", (["in"], ctypes.c_wchar_p, "pwstrDeviceId"), (["in"], ctypes.c_void_p, "key"), (["out"], ctypes.c_void_p, "pv")),
        COMMETHOD([], HRESULT, "SetPropertyValue", (["in"], ctypes.c_wchar_p, "pwstrDeviceId"), (["in"], ctypes.c_void_p, "key"), (["in"], ctypes.c_void_p, "pv")),
        COMMETHOD([], HRESULT, "SetDefaultEndpoint", (["in"], ctypes.c_wchar_p, "wszDeviceId"), (["in"], ctypes.c_int, "eRole")),
        COMMETHOD([], HRESULT, "SetEndpointVisibility", (["in"], ctypes.c_wchar_p, "wszDeviceId"), (["in"], ctypes.c_int, "bVisible")),
    ]


_CLSID_POLICY_CONFIG = GUID("{870af99c-171d-4f9e-af0d-e63df40c2bc9}")


class _CGUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _DEVPROPKEY(ctypes.Structure):
    _fields_ = [("fmtid", _CGUID), ("pid", wintypes.ULONG)]


_PKEY_BT_BATTERY = _DEVPROPKEY(
    _CGUID(0x104EA319, 0x6EE2, 0x4701, (ctypes.c_ubyte * 8)(0xBD, 0x47, 0x8D, 0xDB, 0xF4, 0x25, 0xBB, 0xE5)),
    2,
)
_PKEY_FRIENDLY_NAME = _DEVPROPKEY(
    _CGUID(0xA45C254E, 0xDF1C, 0x4EFD, (ctypes.c_ubyte * 8)(0x80, 0x20, 0x67, 0xD1, 0x46, 0xA8, 0x50, 0xE0)),
    14,
)


def _ensure_com() -> None:
    try:
        comtypes.CoInitialize()
    except OSError:
        pass


def query_bluetooth_batteries() -> Tuple[Dict[str, int], Dict[str, int]]:
    """Query Windows PnP DevNodes in ~2ms for Bluetooth battery levels.

    Returns:
        (by_mac, by_name_lower) dictionaries mapping MAC/name to 0..100%.
    """
    by_mac: Dict[str, int] = {}
    by_name: Dict[str, int] = {}
    try:
        cfgmgr = ctypes.WinDLL("cfgmgr32")
    except OSError:
        return by_mac, by_name

    flags = 0x1 | 0x100  # CM_GETIDLIST_FILTER_ENUMERATOR | CM_GETIDLIST_FILTER_PRESENT
    for enum_name in ("BTHENUM", "BTHHFENUM", "BTHLEDEVICE"):
        size = wintypes.ULONG(0)
        if cfgmgr.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), enum_name, flags) != 0 or size.value == 0:
            continue
        buf = ctypes.create_unicode_buffer(size.value)
        if cfgmgr.CM_Get_Device_ID_ListW(enum_name, buf, size.value, flags) != 0:
            continue
        ids = [s for s in ctypes.wstring_at(buf, size.value).split("\0") if s]
        for dev_id in ids:
            devinst = wintypes.DWORD(0)
            if cfgmgr.CM_Locate_DevNodeW(ctypes.byref(devinst), dev_id, 0) != 0:
                continue
            ptype = wintypes.ULONG(0)
            b = (ctypes.c_ubyte * 16)()
            blen = wintypes.ULONG(16)
            rc = cfgmgr.CM_Get_DevNode_PropertyW(
                devinst, ctypes.byref(_PKEY_BT_BATTERY), ctypes.byref(ptype), b, ctypes.byref(blen), 0
            )
            if rc != 0 or blen.value < 1:
                continue
            pct = int(b[0])
            if not (0 <= pct <= 100):
                continue

            m = _FMT_DEVPKEY_BT_MAC_RE.search(dev_id)
            if m:
                by_mac[m.group(1).upper()] = pct

            nbuf = ctypes.create_unicode_buffer(256)
            nlen = wintypes.ULONG(512)
            if (
                cfgmgr.CM_Get_DevNode_PropertyW(
                    devinst, ctypes.byref(_PKEY_FRIENDLY_NAME), ctypes.byref(ptype), nbuf, ctypes.byref(nlen), 0
                )
                == 0
            ):
                fname = nbuf.value.strip()
                clean = fname.replace(" Hands-Free AG", "").replace(" Hands-Free", "").strip().lower()
                if clean:
                    by_name[clean] = pct
    return by_mac, by_name


def _get_enumerator() -> IMMDeviceEnumerator:
    _ensure_com()
    return comtypes.CoCreateInstance(CLSID_MMDeviceEnumerator, IMMDeviceEnumerator, CLSCTX_ALL)


def get_default_output_endpoint_id() -> Optional[str]:
    try:
        enum = _get_enumerator()
        dev = enum.GetDefaultAudioEndpoint(EDataFlow.eRender.value, ERole.eMultimedia.value)
        return dev.GetId()
    except Exception:
        return None


def set_default_output_endpoint_id(endpoint_id: str) -> bool:
    """Switch Windows default render endpoint for Console, Multimedia, and Communications roles."""
    try:
        _ensure_com()
        pc = comtypes.CoCreateInstance(_CLSID_POLICY_CONFIG, _IPolicyConfig, CLSCTX_ALL)
        for role in (0, 1, 2):  # eConsole, eMultimedia, eCommunications
            pc.SetDefaultEndpoint(endpoint_id, role)
        return True
    except Exception:
        return False


def _read_endpoint_properties(dev) -> Dict[Tuple[str, int], object]:
    vals: Dict[Tuple[str, int], object] = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            props = dev.OpenPropertyStore(0)
            count = props.GetCount()
            for j in range(count):
                key = props.GetAt(j)
                try:
                    val = props.GetValue(key).GetValue()
                    vals[(str(key.fmtid).upper(), int(key.pid))] = val
                except Exception:
                    pass
        except Exception:
            pass
    return vals


def get_endpoint_volume(endpoint_id: str) -> Tuple[float, bool]:
    """Return (scalar_volume 0..1, is_muted) for a CoreAudio endpoint."""
    try:
        enum = _get_enumerator()
        dev = enum.GetDevice(endpoint_id)
        iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        vol = iface.QueryInterface(IAudioEndpointVolume)
        scalar = float(vol.GetMasterVolumeLevelScalar())
        muted = bool(vol.GetMute())
        return scalar, muted
    except Exception:
        return 1.0, False


def set_endpoint_volume(endpoint_id: str, scalar: float) -> bool:
    try:
        enum = _get_enumerator()
        dev = enum.GetDevice(endpoint_id)
        iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        vol = iface.QueryInterface(IAudioEndpointVolume)
        vol.SetMasterVolumeLevelScalar(max(0.0, min(1.0, float(scalar))), None)
        return True
    except Exception:
        return False


def set_endpoint_mute(endpoint_id: str, muted: bool) -> bool:
    try:
        enum = _get_enumerator()
        dev = enum.GetDevice(endpoint_id)
        iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        vol = iface.QueryInterface(IAudioEndpointVolume)
        vol.SetMute(1 if muted else 0, None)
        return True
    except Exception:
        return False


def enumerate_output_devices(pa: Optional[pyaudio.PyAudio] = None) -> List[AudioDeviceInfo]:
    """Enumerate all active Windows WASAPI playback endpoints enriched with Bluetooth & PnP info."""
    owns_pa = pa is None
    if owns_pa:
        pa = pyaudio.PyAudio()

    devices: List[AudioDeviceInfo] = []
    try:
        wasapi_info = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        wasapi_idx = wasapi_info["index"]
    except Exception:
        if owns_pa:
            pa.terminate()
        return devices

    # Index WASAPI render & loopback PyAudio devices by name
    pa_outputs: Dict[str, dict] = {}
    pa_loopbacks: Dict[str, dict] = {}
    for i in range(pa.get_device_count()):
        info = pa.get_device_info_by_index(i)
        if info.get("hostApi") != wasapi_idx:
            continue
        name = str(info.get("name", ""))
        if info.get("isLoopbackDevice", False):
            base_name = name[:-11].strip() if name.endswith(" [Loopback]") else name
            pa_loopbacks[base_name] = info
        elif int(info.get("maxOutputChannels", 0)) > 0:
            pa_outputs[name] = info

    default_id = get_default_output_endpoint_id()
    bt_mac_bat, bt_name_bat = query_bluetooth_batteries()

    try:
        enum = _get_enumerator()
        collection = enum.EnumAudioEndpoints(EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value)
        count = collection.GetCount()
        for idx in range(count):
            dev = collection.Item(idx)
            endpoint_id = dev.GetId()
            props = _read_endpoint_properties(dev)

            friendly_name = str(
                props.get(("{A45C254E-DF1C-4EFD-8020-67D146A850E0}", 14))
                or props.get(("{A45C254E-DF1C-4EFD-8020-67D146A850E0}", 2))
                or "Audio Output"
            )
            endpoint_desc = str(props.get(("{A45C254E-DF1C-4EFD-8020-67D146A850E0}", 2)) or "")
            adapter_name = str(props.get(("{B3F8FA53-0004-438E-9003-51A46E139BFC}", 6)) or "")
            enumerator_name = str(props.get(("{A45C254E-DF1C-4EFD-8020-67D146A850E0}", 24)) or "").upper()
            driver_inf = str(props.get(("{83DA6326-97A6-4088-9453-A1923F573B29}", 3)) or "").lower()
            hw_path = str(props.get(("{B3F8FA53-0004-438E-9003-51A46E139BFC}", 2)) or "")
            form_code = int(props.get(("{1DA5D803-D492-4EDD-8C23-E0C0FFEE7F0E}", 0)) or 0)
            sibling_id = props.get(("{B3F8FA53-0004-438E-9003-51A46E139BFC}", 41))
            form_factor = _FORM_FACTORS.get(form_code, "Audio Output")

            is_bt_hfp = (
                "BTHHFENUM" in enumerator_name
                or "bthhfenum" in driver_inf
                or "bthhfpaudio" in driver_inf
                or "hands-free" in friendly_name.lower()
            )
            is_bt_a2dp = (
                not is_bt_hfp
                and (
                    "BTHENUM" in enumerator_name
                    or "btha2dp" in driver_inf
                    or "0000110b-0000-1000-8000-00805f9b34fb" in hw_path.lower()
                )
            )
            is_bluetooth = is_bt_a2dp or is_bt_hfp

            if is_bluetooth and adapter_name:
                short_name = adapter_name
            elif endpoint_desc and endpoint_desc.lower() not in ("speakers", "headphones", "headset"):
                short_name = endpoint_desc
            elif adapter_name:
                short_name = adapter_name
            else:
                short_name = friendly_name

            fname_lower = friendly_name.lower()
            is_virtual = (
                not is_bluetooth
                and (
                    any(kw in fname_lower for kw in _VIRTUAL_KEYWORDS)
                    or enumerator_name == "ROOT"
                )
            )

            if is_bt_a2dp:
                transport = DeviceTransport.BLUETOOTH_A2DP
            elif is_bt_hfp:
                transport = DeviceTransport.BLUETOOTH_HFP
            elif is_virtual:
                transport = DeviceTransport.VIRTUAL
            else:
                transport = DeviceTransport.WIRED

            mac_match = _FMT_DEVPKEY_BT_MAC_RE.search(hw_path)
            bt_mac = mac_match.group(1).upper() if mac_match else None

            battery = None
            if bt_mac and bt_mac in bt_mac_bat:
                battery = bt_mac_bat[bt_mac]
            elif is_bluetooth and short_name.lower() in bt_name_bat:
                battery = bt_name_bat[short_name.lower()]

            pa_dev = pa_outputs.get(friendly_name)
            pa_lb = pa_loopbacks.get(friendly_name)
            if pa_dev is None:
                # Fallback substring match if driver name has minor whitespace differences
                for k, v in pa_outputs.items():
                    if k.lower() == fname_lower:
                        pa_dev = v
                        break
            if pa_lb is None:
                for k, v in pa_loopbacks.items():
                    if k.lower() == fname_lower:
                        pa_lb = v
                        break

            sample_rate = int(pa_dev["defaultSampleRate"]) if pa_dev else 48000
            channels = int(pa_dev["maxOutputChannels"]) if pa_dev else 2

            devices.append(
                AudioDeviceInfo(
                    endpoint_id=endpoint_id,
                    friendly_name=friendly_name,
                    short_name=short_name,
                    transport=transport,
                    form_factor=form_factor,
                    sample_rate=sample_rate,
                    channels=channels,
                    is_default=(endpoint_id == default_id),
                    is_present=True,
                    is_virtual=is_virtual,
                    is_bluetooth=is_bluetooth,
                    is_hands_free=is_bt_hfp,
                    bluetooth_mac=bt_mac,
                    battery_percent=battery,
                    pyaudio_index=int(pa_dev["index"]) if pa_dev else None,
                    loopback_index=int(pa_lb["index"]) if pa_lb else None,
                    loopback_sample_rate=int(pa_lb["defaultSampleRate"]) if pa_lb else None,
                    loopback_channels=int(pa_lb["maxInputChannels"]) if pa_lb else None,
                    sibling_endpoint_id=str(sibling_id) if sibling_id else None,
                )
            )
    finally:
        if owns_pa:
            pa.terminate()

    # Sort: Bluetooth A2DP first, then Wired, then Virtual, then Hands-Free
    order = {
        DeviceTransport.BLUETOOTH_A2DP: 0,
        DeviceTransport.WIRED: 1,
        DeviceTransport.VIRTUAL: 2,
        DeviceTransport.BLUETOOTH_HFP: 3,
    }
    devices.sort(key=lambda d: (order.get(d.transport, 9), not d.is_default, d.short_name.lower()))
    return devices


def open_bluetooth_settings() -> None:
    """Launch Windows Bluetooth & Devices settings page."""
    try:
        subprocess.Popen(["cmd", "/c", "start", "", "ms-settings:bluetooth"], shell=False)
    except Exception:
        pass
