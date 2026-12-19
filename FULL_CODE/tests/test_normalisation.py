"""Test Suites 3 & 4: Multilingual normalisation, emojis, typos, and transliteration."""

from datetime import datetime

from feedback_engine.contracts import RawRecord, SourceChannel
from feedback_engine.normalisation import normalize_record


def _mk(text: str, channel: SourceChannel = SourceChannel.APP_RATING) -> RawRecord:
    return RawRecord(
        record_id="REC-N1",
        source_channel=channel,
        store_id="S-01",
        timestamp=datetime(2026, 11, 10, 12, 0),
        raw_text=text,
    )


def test_whatsapp_shorthand_and_call_boilerplate():
    w = normalize_record(_mk("chlr #2 temp +9C oot milk", SourceChannel.STAFF_WHATSAPP))
    assert "chiller" in w.norm_text
    assert "temperature" in w.norm_text
    assert "out of stock" in w.norm_text
    assert w.has_numeric_unit is True
    assert "chiller" in w.asset_entities

    c = normalize_record(
        _mk("Thank you for calling support. Caller: billing pos hang. Have a nice day.", SourceChannel.CALL_TRANSCRIPT)
    )
    assert "thank you for calling" not in c.norm_text
    assert "billing pos hang" in c.norm_text


def test_elongations_emojis_typos_and_indic_language_tags():
    n1 = normalize_record(_mk("freeezer meltedd baaaad 😡", SourceChannel.ONLINE_REVIEW))
    assert "[emoji_angry]" in n1.norm_text
    assert "freezer" in n1.norm_text
    assert "melted" in n1.norm_text

    n2 = normalize_record(_mk("doodh kharab nikla keeda tha...", SourceChannel.ONLINE_REVIEW))
    assert "HINGLISH" in n2.detected_languages
    assert n2.is_truncated is True

    n3 = normalize_record(_mk("paal keduthu pochu puchi iruku", SourceChannel.APP_RATING))
    assert "TA_ROMAN" in n3.detected_languages

    n4 = normalize_record(_mk("burshi lagli ghaan vaas aahe", SourceChannel.ONLINE_REVIEW))
    assert "MR_ROMAN" in n4.detected_languages
