"""Optional camera-reseller keyword presets. Excludes are offered, never forced."""

CAMERA_PRESETS = {
    "compact_camera": {
        "label": "Máy ảnh kỹ thuật số / compact",
        "include_keywords": [
            "デジカメ",
            "コンデジ",
            "デジタルカメラ",
            "EXILIM",
            "IXY",
            "Cyber-shot",
            "サイバーショット",
            "COOLPIX",
            "FinePix",
            "LUMIX",
            "PowerShot",
            "まとめ売り",
        ],
        "exclude_keywords": ["ジャンク", "部品取り", "箱のみ", "充電器のみ", "レンズのみ", "ケースのみ"],
        "include_mode": "any",
    },
    "junk_repair": {
        "label": "Máy hỏng để sửa (ジャンク)",
        "include_keywords": ["ジャンク", "部品取り", "動作未確認"],
        "exclude_keywords": ["箱のみ", "充電器のみ", "レンズのみ"],
        "include_mode": "any",
    },
}
