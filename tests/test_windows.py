import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pet.core.behavior import Behavior, Bounds, State
from pet.platform.geometry import (
    Anchor,
    Rect,
    WindowInfo,
    active_window_class,
    find_jump_target,
    find_landing_top,
    find_snap_anchor,
    has_fullscreen_window,
    resolve_anchor,
)

SCREEN = Rect(70, 27, 1536, 960)
SIDE = 144
SEAM = 14


class WindowSnapTest(unittest.TestCase):
    def test_snap_to_floating_window_top(self):
        win = WindowInfo(1, Rect(300, 300, 900, 750), "wechat")
        res = find_snap_anchor([win], 450, 300 - SIDE + 10, SIDE, SEAM, SCREEN)
        self.assertIsNotNone(res)
        anchor, sx, sy, _ = res
        self.assertEqual(anchor.edge, "top")
        self.assertEqual((sx, sy), (450, 300 - SIDE))

    def test_maximized_window_skips_top_and_snaps_sides(self):
        max_win = WindowInfo(1, Rect(70, 27, 1536, 960), "cursor")
        # 顶边贴着系统顶栏，没有站立空间，不应吸附顶边。
        self.assertIsNone(find_snap_anchor([max_win], 600, 30, SIDE, SEAM, SCREEN))
        # 左边内侧吸附，朝右探头。
        res_l = find_snap_anchor([max_win], 75, 400, SIDE, SEAM, SCREEN)
        self.assertIsNotNone(res_l)
        self.assertEqual((res_l[0].edge, res_l[3]), ("left_in", 1))
        self.assertEqual(res_l[1], 70 - SEAM)
        # 右边内侧吸附，朝左探头。
        res_r = find_snap_anchor([max_win], 1536 - SIDE - 5, 400, SIDE, SEAM, SCREEN)
        self.assertIsNotNone(res_r)
        self.assertEqual((res_r[0].edge, res_r[3]), ("right_in", -1))
        self.assertEqual(res_r[1], 1536 - SIDE + SEAM)

    def test_floating_window_outside_peek(self):
        win = WindowInfo(1, Rect(400, 200, 1000, 750), "wechat")
        # 拖到悬浮窗左侧外面 -> 朝左向外探头
        res_l = find_snap_anchor([win], 400 - SIDE + 8, 350, SIDE, SEAM, SCREEN)
        self.assertEqual((res_l[0].edge, res_l[3]), ("left_out", -1))
        self.assertEqual(res_l[1], 400 - SIDE + SEAM)
        # 拖到悬浮窗右侧外面 -> 朝右向外探头
        res_r = find_snap_anchor([win], 1000 - 10, 350, SIDE, SEAM, SCREEN)
        self.assertEqual((res_r[0].edge, res_r[3]), ("right_out", 1))
        self.assertEqual(res_r[1], 1000 - SEAM)

    def test_drag_body_center_directly_onto_window_edge(self):
        # 复现用户反馈：拖动时把猫中心（光标）直接放在窗口左右边正上方，不应落入盲区
        win = WindowInfo(1, Rect(400, 130, 1100, 820), "wechat")
        # 猫中心刚好在右边偏内 5px（cx=1095 => x=1023）
        res_in = find_snap_anchor([win], 1095 - SIDE / 2, 400, SIDE, SEAM, SCREEN, top_pad=53)
        self.assertIsNotNone(res_in)
        self.assertEqual((res_in[0].edge, res_in[3]), ("right_in", -1))
        # 猫中心刚好在右边偏外 5px（cx=1105 => x=1033）
        res_out = find_snap_anchor([win], 1105 - SIDE / 2, 400, SIDE, SEAM, SCREEN, top_pad=53)
        self.assertIsNotNone(res_out)
        self.assertEqual((res_out[0].edge, res_out[3]), ("right_out", 1))
        # 高处悬浮窗顶边 y=130（离顶栏 103px），考虑顶部透明留白 53px 后应可站立
        res_top = find_snap_anchor([win], 650, 130 - SIDE + 30, SIDE, SEAM, SCREEN, top_pad=53)
        self.assertIsNotNone(res_top)
        self.assertEqual((res_top[0].edge, res_top[2]), ("top", 130 - SIDE))

    def test_occluded_edge_is_ignored_and_detaches(self):
        bottom = WindowInfo(1, Rect(300, 300, 900, 750), "wechat")
        cover = WindowInfo(2, Rect(200, 150, 1000, 800), "browser")
        # bottom 的顶边完全被 cover 盖住
        self.assertIsNone(find_snap_anchor([bottom, cover], 450, 300 - SIDE, SIDE, SEAM, SCREEN))
        # 原来站着时突然被 cover 盖住 -> resolve 返回 None 触发脱离
        anchor = Anchor(1, "top", 150)
        self.assertIsNotNone(resolve_anchor([bottom], anchor, SIDE, SEAM, SCREEN))
        self.assertIsNone(resolve_anchor([bottom, cover], anchor, SIDE, SEAM, SCREEN))

    def test_follows_window_move_and_detaches_on_close(self):
        win1 = WindowInfo(1, Rect(300, 300, 900, 750), "wechat")
        anchor = Anchor(1, "left_in", 120)
        st1 = resolve_anchor([win1], anchor, SIDE, SEAM, SCREEN)
        self.assertEqual((st1.x, st1.y, st1.facing), (300 - SEAM, 420, 1))
        # 窗口向右下方移动 (+100, +50)
        win2 = WindowInfo(1, Rect(400, 350, 1000, 800), "wechat")
        st2 = resolve_anchor([win2], anchor, SIDE, SEAM, SCREEN)
        self.assertEqual((st2.x, st2.y), (400 - SEAM, 470))
        # 窗口关闭
        self.assertIsNone(resolve_anchor([], anchor, SIDE, SEAM, SCREEN))

    def test_gravity_fall_lands_on_window_top(self):
        win = WindowInfo(1, Rect(300, 400, 900, 750), "wechat")
        hit = find_landing_top([win], 450, 400 - SIDE - 10, 400 - SIDE + 8, SIDE, SCREEN)
        self.assertIsNotNone(hit)
        anchor, sx, sy = hit
        self.assertEqual((anchor.wid, anchor.edge, sx, sy), (1, "top", 450, 400 - SIDE))

    def test_cling_behavior_state(self):
        b = Behavior(Bounds(70, 1392, 816, 27), 500, 500, gravity=True)
        b.cling(56, 400, 1)
        self.assertIs(b.state, State.CLING)
        for _ in range(500):
            b.update(0.1)
        # 长时间扒着不会睡着或掉下去
        self.assertIs(b.state, State.CLING)
        b.click()
        self.assertIs(b.state, State.CLING)
        b.uncling()
        self.assertIs(b.state, State.FALL)

    def test_cross_window_jump_and_fullscreen_detection(self):
        w1 = WindowInfo(1, Rect(150, 420, 520, 800), "cursor", is_active=True)
        w2 = WindowInfo(2, Rect(620, 360, 1080, 760), "wechat")
        # 站在 w1 顶边右侧，应能发现隔壁的 w2 顶边作为跳跃目标
        target = find_jump_target([w1, w2], 1, 370, 420 - SIDE, SIDE, SCREEN, top_pad=53)
        self.assertIsNotNone(target)
        anchor, land_x, land_y, _, _ = target
        self.assertEqual((anchor.wid, anchor.edge, land_y), (2, "top", 360 - SIDE))
        self.assertTrue(620 <= land_x <= 1080 - SIDE)

        # 如果 w2 被靠顶无站立空间的大窗口盖住，则 w2 不可跳、也没有别的目标
        cover = WindowInfo(3, Rect(580, 27, 1536, 960), "chrome")
        self.assertIsNone(find_jump_target([w1, w2, cover], 1, 370, 420 - SIDE, SIDE, SCREEN, top_pad=53))

        # 全屏检测与活跃应用识别
        full = Rect(0, 0, 1536, 960)
        self.assertFalse(has_fullscreen_window([w1, w2], full))
        self.assertEqual(active_window_class([w1, w2]), "cursor")
        fs = WindowInfo(4, Rect(0, 0, 1536, 960), "mpv", is_fullscreen=True)
        self.assertTrue(has_fullscreen_window([w1, fs], full))


if __name__ == "__main__":
    unittest.main()
