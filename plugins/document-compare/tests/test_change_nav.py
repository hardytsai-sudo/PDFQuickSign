# -*- coding: utf-8 -*-
"""DC-B1 變更導航測試。

驗證 build_change_index / ChangeNavigator / build_minimap / format_minimap /
format_navigator_state：
- 導覽序列與 diff 清單一致（next/prev 依序走訪）
- wrap-around 行為
- 跳頁（goto_page）
- minimap 每頁色塊與變更頁一致
- 狀態格式化
"""
import sys
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

from service import (
    build_change_index,
    ChangeNavigator,
    build_minimap,
    format_minimap,
    format_navigator_state,
)


def _changes():
    return [
        {"page": 0, "kind": "added", "text": "+ 新增條款"},
        {"page": 2, "kind": "replaced", "text": "~ 金額修改"},
        {"page": 2, "kind": "removed", "text": "- 舊段落"},
        {"page": 5, "kind": "added", "text": "+ 附錄"},
    ]


class TestBuildChangeIndex:
    def test_sequence_and_pages(self):
        idx = build_change_index(_changes())
        assert len(idx) == 4
        assert [c["index"] for c in idx] == [1, 2, 3, 4]
        # 0-based page preserved from input
        assert [c["page"] for c in idx] == [0, 2, 2, 5]

    def test_sorted_by_page_then_order(self):
        raw = [
            {"page": 3, "kind": "added", "text": "c"},
            {"page": 1, "kind": "removed", "text": "a"},
            {"page": 3, "kind": "replaced", "text": "d"},
        ]
        idx = build_change_index(raw)
        assert [c["text"] for c in idx] == ["a", "c", "d"]

    def test_empty_input(self):
        assert build_change_index([]) == []
        assert build_change_index(None) == []

    def test_non_dict_entries_skipped(self):
        idx = build_change_index(["junk", 42, None, {"page": 0, "kind": "added"}])
        assert len(idx) == 1
        assert idx[0]["page"] == 0

    def test_invalid_page_raises(self):
        try:
            build_change_index([{"page": "abc", "kind": "added"}])
            assert False, "應拋 ValueError"
        except ValueError:
            pass

    def test_negative_page_raises(self):
        try:
            build_change_index([{"page": -1}])
            assert False, "應拋 ValueError"
        except ValueError:
            pass

    def test_missing_kind_text_default_empty(self):
        idx = build_change_index([{"page": 0}])
        assert idx[0]["kind"] == ""
        assert idx[0]["text"] == ""


class TestChangeNavigator:
    def test_initial_position(self):
        nav = ChangeNavigator(build_change_index(_changes()))
        assert nav.position == 1
        assert nav.current["index"] == 1

    def test_empty_navigator(self):
        nav = ChangeNavigator([])
        assert nav.total == 0
        assert nav.next() is None
        assert nav.prev() is None
        assert nav.current is None
        assert nav.position == 0

    def test_next_sequence_matches_diff_list(self):
        idx = build_change_index(_changes())
        nav = ChangeNavigator(idx)
        seen = [nav.current["index"]]
        while nav.next() is not None:
            cur = nav.current
            if cur["index"] in seen:
                break  # no wrap: stays at last
            seen.append(cur["index"])
        assert seen == [1, 2, 3, 4]

    def test_prev_sequence_reversed(self):
        nav = ChangeNavigator(build_change_index(_changes()))
        while nav.next() is not None and nav.current["index"] < 4:
            pass
        assert nav.position == 4
        seen = [nav.position]
        while nav.prev() is not None:
            if nav.position in seen:
                break  # no wrap: stays at first
            seen.append(nav.position)
        assert seen == [4, 3, 2, 1]

    def test_no_wrap_stays_at_bounds(self):
        nav = ChangeNavigator(build_change_index(_changes()))
        for _ in range(10):
            nav.next()
        assert nav.position == 4  # stays at last
        nav.prev(); nav.prev(); nav.prev(); nav.prev()
        for _ in range(10):
            nav.prev()
        assert nav.position == 1  # stays at first

    def test_wrap_around_next(self):
        nav = ChangeNavigator(build_change_index(_changes()), wrap=True)
        # Advance to the last change with a bounded loop (wrap mode never
        # returns None, so an unbounded while-loop would spin forever).
        for _ in range(len(nav.changes) - 1):
            nav.next()
        assert nav.position == 4
        item = nav.next()
        assert item is not None and item["index"] == 1

    def test_wrap_around_prev(self):
        nav = ChangeNavigator(build_change_index(_changes()), wrap=True)
        item = nav.prev()
        assert item is not None and item["index"] == 4

    def test_goto_page_first_match(self):
        nav = ChangeNavigator(build_change_index(_changes()))
        item = nav.goto_page(2)
        assert item is not None
        # first change on page 2 is the 'replaced' one (index 2)
        assert item["page"] == 2 and item["kind"] == "replaced"

    def test_goto_page_no_match_cursor_unchanged(self):
        nav = ChangeNavigator(build_change_index(_changes()))
        nav.next()
        before = nav.position
        assert nav.goto_page(99) is None
        assert nav.position == before

    def test_pages_touched(self):
        nav = ChangeNavigator(build_change_index(_changes()))
        assert nav.pages_touched() == [0, 2, 5]


class TestBuildMinimap:
    def test_changed_pages_match_changes(self):
        mm = build_minimap(6, _changes())
        assert len(mm) == 6
        changed = [c["page"] for c in mm if c["status"] == "changed"]
        assert changed == [0, 2, 5]

    def test_change_counts(self):
        mm = build_minimap(6, _changes())
        by_page = {c["page"]: c["count"] for c in mm}
        assert by_page[0] == 1
        assert by_page[2] == 2
        assert by_page[5] == 1
        assert by_page[1] == 0

    def test_no_changes(self):
        mm = build_minimap(3, [])
        assert all(c["status"] == "unchanged" for c in mm)

    def test_zero_pages(self):
        assert build_minimap(0, _changes()) == []

    def test_out_of_range_page_ignored(self):
        mm = build_minimap(2, [{"page": 7, "kind": "added"}])
        assert all(c["status"] == "unchanged" for c in mm)

    def test_invalid_total_raises(self):
        try:
            build_minimap(-1, [])
            assert False, "應拋 ValueError"
        except ValueError:
            pass
        try:
            build_minimap("abc", [])
            assert False, "應拋 ValueError"
        except ValueError:
            pass


class TestFormatMinimap:
    def test_render_blocks(self):
        mm = build_minimap(4, [{"page": 1, "kind": "added"}])
        text = format_minimap(mm)
        # 1-based page numbers in the rendering
        assert "2:■" in text
        assert "1:□" in text and "3:□" in text and "4:□" in text

    def test_empty(self):
        assert format_minimap([]) == ""


class TestFormatNavigatorState:
    def test_with_changes(self):
        nav = ChangeNavigator(build_change_index(_changes()))
        text = format_navigator_state(nav)
        assert "1/4" in text
        assert "第 1 頁" in text

    def test_empty(self):
        assert format_navigator_state(ChangeNavigator([])) == "沒有變更。"
        assert format_navigator_state(None) == "沒有變更。"
