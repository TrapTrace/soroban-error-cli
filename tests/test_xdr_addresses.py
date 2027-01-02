import base64
import struct

from traptrace_cli.xdr_decoder import (
    STRKEY_VERSION_ACCOUNT,
    STRKEY_VERSION_CONTRACT,
    XdrReader,
    decode_diagnostic_event,
    decode_scval,
    encode_strkey,
)

ZERO_ACCOUNT = "GAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAWHF"


def _crc16(data):
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def _check_strkey(text, version, payload):
    raw = base64.b32decode(text)
    assert len(raw) == 35
    assert raw[0] == version
    assert raw[1:33] == payload
    assert struct.unpack("<H", raw[33:]) [0] == _crc16(raw[:33])


def _account_scval(key):
    # SCV_ADDRESS(18), SC_ADDRESS_TYPE_ACCOUNT(0), PUBLIC_KEY_TYPE_ED25519(0), key
    return struct.pack(">iii", 18, 0, 0) + key


def test_zero_account_matches_known_strkey():
    assert encode_strkey(STRKEY_VERSION_ACCOUNT, bytes(32)) == ZERO_ACCOUNT


def test_account_address_decodes_to_strkey_and_keeps_stream_aligned():
    key = bytes(range(32))
    reader = XdrReader(_account_scval(key) + struct.pack(">iI", 3, 42))
    addr = decode_scval(reader)
    assert addr.startswith("G") and len(addr) == 56
    _check_strkey(addr, STRKEY_VERSION_ACCOUNT, key)
    # the value after the address must still decode (used to be garbage)
    assert decode_scval(reader) == 42
    assert reader.remaining() == 0


def test_contract_address_decodes_to_strkey():
    key = bytes([7]) * 32
    reader = XdrReader(struct.pack(">ii", 18, 1) + key)
    addr = decode_scval(reader)
    assert addr.startswith("C") and len(addr) == 56
    _check_strkey(addr, STRKEY_VERSION_CONTRACT, key)
    assert reader.remaining() == 0


def test_unknown_account_key_type_is_reported_not_misread():
    assert decode_scval(XdrReader(struct.pack(">iii", 18, 0, 5))) == "<Account key type=5>"


def test_diagnostic_event_with_account_topic_and_data_after_it():
    key = bytes([9]) * 32
    cid = bytes([1]) * 32
    xdr = (
        struct.pack(">i", 1)            # in_successful_contract_call
        + struct.pack(">ii", 0, 1) + cid  # ext, has contract id
        + struct.pack(">i", 2)          # type: diagnostic
        + struct.pack(">i", 0)          # body v0
        + struct.pack(">I", 2)          # two topics
        + struct.pack(">ii", 15, 8) + b"transfer"
        + _account_scval(key)
        + struct.pack(">iI", 3, 7)      # data: u32 7
    )
    ev = decode_diagnostic_event(base64.b64encode(xdr).decode())
    assert "error" not in ev
    assert ev["topics"][0] == "transfer"
    _check_strkey(ev["topics"][1], STRKEY_VERSION_ACCOUNT, key)
    assert ev["data"] == 7
    _check_strkey(ev["contract_id"], STRKEY_VERSION_CONTRACT, cid)
