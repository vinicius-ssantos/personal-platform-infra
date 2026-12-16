#!/usr/bin/env python3
"""Transfer a preverified encrypted recovery artifact (not a scheduler)."""
import hashlib
import re
import uuid
import importlib.util
from pathlib import Path


def transfer(client, bucket, ciphertext, expected_sha256, budget_check, writer_lock):
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,61}[a-z0-9]', bucket):
        raise ValueError('invalid bucket')
    if not re.fullmatch(r'[0-9a-f]{64}', expected_sha256):
        raise ValueError('invalid expected hash')
    if not ciphertext or len(ciphertext) > 10 * 1024 * 1024:
        raise ValueError('invalid artifact size')
    digest = hashlib.sha256(ciphertext).hexdigest()
    if digest != expected_sha256:
        raise ValueError('artifact hash mismatch')
    with writer_lock:
        budget_check(client, bucket, len(ciphertext))
        key = 'vps-m6/recovery/' + uuid.uuid4().hex + '.gpg'
        try:
            client.put_object(Bucket=bucket, Key=key, Body=ciphertext,
                              ContentType='application/octet-stream', Metadata={'sha256': digest})
        except Exception as exc:
            raise RuntimeError(f'PUT outcome uncertain; reconcile object {key}') from exc
        try:
            response = client.get_object(Bucket=bucket, Key=key)
        except Exception as exc:
            raise RuntimeError(f'PUT may have succeeded; reconcile object {key}') from exc
        stream = response['Body']
        try:
            downloaded = stream.read(len(ciphertext) + 1)
        finally:
            stream.close()
        if hashlib.sha256(downloaded).hexdigest() != digest or response.get('Metadata', {}).get('sha256') != digest:
            raise RuntimeError(f'round-trip verification failed; reconcile object {key}')
    return key, digest


def transfer_with_local_lock(client, bucket, ciphertext, expected_sha256, state_dir):
    """Use the shared M6 writer lock; all writers must use the same state directory."""
    path = Path(__file__).with_name('vps-m6-r2-transport.py')
    spec = importlib.util.spec_from_file_location('m6_r2_transport', path)
    transport = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(transport)
    return transfer(client, bucket, ciphertext, expected_sha256,
                    transport.require_upload_budget, transport.writer_lock(state_dir))
