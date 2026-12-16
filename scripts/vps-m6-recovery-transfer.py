#!/usr/bin/env python3
"""Compatibility wrapper for preverified encrypted recovery artifacts."""
import importlib.util
from pathlib import Path
import uuid

_path = Path(__file__).with_name("vps-m6-r2-transport.py")
_spec = importlib.util.spec_from_file_location("m6_r2_transport", _path)
transport = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(transport)


def transfer(client, bucket, ciphertext, expected_sha256, budget_check, writer_lock):
    key = "vps-m6/recovery/" + uuid.uuid4().hex + ".gpg"
    with writer_lock:
        result = transport.put_verified(client, bucket, key, ciphertext,
                                        expected_sha256, "recovery",
                                        10 * 1024 * 1024, budget_check)
    return result["object"], result["sha256"]


def transfer_with_local_lock(client, bucket, ciphertext, expected_sha256, state_dir):
    return transfer(client, bucket, ciphertext, expected_sha256,
                    transport.require_upload_budget, transport.writer_lock(state_dir))
