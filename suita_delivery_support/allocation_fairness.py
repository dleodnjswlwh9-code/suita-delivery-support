"""Rev32 original-model guard. No target-based excess-delivery restriction."""
REV32='rev32'

def policy(value):
    if value != REV32:
        raise ValueError('この例題は元の配分・配送モデルのみを使用します。画面を再読み込みしてください。')
    return REV32
