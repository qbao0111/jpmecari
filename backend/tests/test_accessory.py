import pytest

from app.matching.accessory import is_accessory
from app.matching.normalize import normalize_text

CAMERAS = [  # real Mercari titles (search: canon ixy 650)
    "Canon IXY650 デジタルカメラ 本体・充電器・メディア付き",
    "【新品 未開封】 キヤノン CANON デジタルカメラ IXY ( イクシー ) Wi-Fi対応 / 光学12倍ズーム シルバー IXY 650 M 未使用 送料無料",
    "【中古】Canon キヤノン IXY 650 ブラック コンパクトデジタルカメラ 元箱付き",
    "Canon IXY 650M デジタルカメラ 訳あり",
    "b209 Canon IXY 650コンパクトデジタルカメラ 本体",
    "【動作品・特典あり】Canon IXY 650 SILVER デジタルカメラ",
    "Canon IXY 650 ブラック バッテリー付き",
    "キャノン IXY650 NB-11L 充電器付属 動作確認済み",
    "Canon IXY 650 本体のみ",
    "Canon IXY 650 純正バッテリー付き 美品",
    "Canon IXY 650 シルバー 動作品 箱・ケース付き",
    "Canon IXY 本体 デジタルカメラ カメラケース 64GBSDカード付き",
    "Canon IXY650m本体充電器バッテリーSanDisk付",
]
ACCESSORIES = [
    "Canon キヤノン CB-2LF 純正充電器 NB-11L NB-11LH対応 IXY PowerShot",  # the one that slipped through
    "Canon IXY 650 対応 互換バッテリー NB-11LH 2個セット",
    "IXY 650 デジタルカメラ用 ケース",
    "Canon NB-11LH 純正バッテリー IXY",
    "IXY650 液晶保護フィルム",
    "Canon IXY 650 取扱説明書のみ",
    "Canon IXY 650 元箱のみ",
    "NB-11L デジカメ 中古バッテリー キヤノン",
    "IXY650 IXY640 IXY630 保護 フィルム OverLay 9H Plus for キヤノン IXY650 IXY640 IXY630 デジタルカメラ 9H 高硬度",
    "kinokoo Canon IXY 650 / IXY 650 M ケース、Canon コンパクトデジタルカメラIXY650 IXY 650 / IXY 650 M カメラに適合す",
]


@pytest.mark.parametrize("title", CAMERAS)
def test_cameras_are_kept(title: str) -> None:
    assert not is_accessory(normalize_text(title))


@pytest.mark.parametrize("title", ACCESSORIES)
def test_accessories_are_detected(title: str) -> None:
    assert is_accessory(normalize_text(title))
