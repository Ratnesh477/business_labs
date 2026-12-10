from ingestion.manifest import Manifest


def test_diff_buckets_new_known_removed():
    m = Manifest()
    m.upsert_success("1", "http://x/1", "content-1")
    m.upsert_success("2", "http://x/2", "content-2")

    diff = m.diff({"2", "3"})
    assert diff["new"] == ["3"]
    assert diff["known"] == ["2"]
    assert diff["removed"] == ["1"]


def test_upsert_success_detects_change_vs_unchanged():
    m = Manifest()
    changed_first_time = m.upsert_success("1", "http://x/1", "content-v1")
    assert changed_first_time is True

    changed_same_content = m.upsert_success("1", "http://x/1", "content-v1")
    assert changed_same_content is False

    changed_new_content = m.upsert_success("1", "http://x/1", "content-v2")
    assert changed_new_content is True


def test_failure_then_retry_policy():
    m = Manifest()
    m.record_failure("9", "http://x/9", "HTTP 500")
    assert m.records["9"].attempts == 1
    assert m.should_retry("9", max_retries=3) is True

    m.record_failure("9", "http://x/9", "HTTP 500")
    m.record_failure("9", "http://x/9", "HTTP 500")
    assert m.records["9"].attempts == 3
    assert m.should_retry("9", max_retries=3) is False


def test_mark_removed_flips_status():
    m = Manifest()
    m.upsert_success("1", "http://x/1", "c")
    m.mark_removed("1")
    assert m.records["1"].status == "removed"


def test_save_and_load_roundtrip(tmp_path):
    path = tmp_path / "manifest.json"
    m = Manifest()
    m.upsert_success("1", "http://x/1", "content")
    m.save(path)

    reloaded = Manifest.load(path)
    assert reloaded.records["1"].content_hash == m.records["1"].content_hash
