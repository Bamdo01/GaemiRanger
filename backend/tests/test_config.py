"""한투 TR ID 바꾸기: 모의는 그대로, 실전은 V→T 이고 해외 잔고만 예외 (CTRP6504R)"""

from app import config


def test_tr_ids(monkeypatch):
    monkeypatch.setattr(config, "REAL", False)
    assert config.tr("VTTC8434R") == "VTTC8434R" and config.tr("VTRP6504R") == "VTRP6504R"
    monkeypatch.setattr(config, "REAL", True)
    assert config.tr("VTTC8434R") == "TTTC8434R"  # 국내 잔고
    assert config.tr("VTTC0012U") == "TTTC0012U"  # 주문 (바뀌면 안 됨)
    assert config.tr("VTTC0011U") == "TTTC0011U"
    assert config.tr("VTRP6504R") == "CTRP6504R"  # 해외 체결기준현재잔고는 C
    assert config.tr("FHKST01010100") == "FHKST01010100"  # 시세 TR 은 그대로
