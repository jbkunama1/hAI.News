import time
from flask import jsonify
from app import app, lock, wake

last_manual = [0.0]

@app.post('/api/refresh')
def public_refresh():
    if lock.locked():
        return jsonify(ok=True, refreshing=True)
    left = 60 - (time.time() - last_manual[0])
    if left > 0:
        return jsonify(ok=True, refreshing=False, wait=int(left) + 1)
    last_manual[0] = time.time()
    wake.set()
    return jsonify(ok=True, refreshing=True)
