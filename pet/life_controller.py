"""把养成规则接到桌面上：上课、打工、游玩的开始与暂停、使用物品、提示、进度牌和生病表现。"""

import math

from .core.behavior import Behavior, State
from .core.companion import STUDY_LINES, WORK_LINES
from .core.life import catalog as C
from .core.life.life import Event, Life
from .core.life.stats import SICK_NAMES
from .ui.desk import StatusTag

IMPORTANT = {"course", "graduate", "paid", "played", "stopped", "sick", "cured"}
PROP_STATES = (State.IDLE, State.REACT, State.DRAG)
COMFORT_LINES = ["舒服多啦～", "香香的！", "呼噜呼噜～"]
MEDICINE_LINES = ["苦苦的…不过舒服多了", "吃完药好多啦"]


class LifeController:
    """操作类方法成功时返回 None，做不了时返回原因。"""

    def __init__(self, pet, life: Life):
        self.pet = pet  # PetController
        self.model = life
        self.tag = StatusTag()
        self._playing_at = ""  # 正在玩的地方，回来时用来算亲密度

    @property
    def busy(self) -> bool:
        return self.model.activity is not None

    @property
    def sick(self) -> bool:
        return self.model.stats.sick > 0

    @property
    def sleeping(self) -> bool:
        return self.pet.window.isVisible() and self.pet.behavior.state is State.SLEEP

    @property
    def paused(self) -> bool:
        """玩道具或睡觉时，手头的活动原地不动。"""
        return self.pet.playing or self.sleeping

    # ---- 时间推进 ----

    def tick(self, dt: float):
        was_busy = self.busy
        self._playing_at = self.model.activity.key if was_busy and self.model.activity.kind == "play" else ""
        self._report(self.model.tick(dt, sleeping=self.sleeping, paused=self.pet.playing))
        self.apply_condition()
        if was_busy != self.busy:
            self._activity_changed()
        self.refresh_tag()

    def apply_condition(self):
        """生病时走得慢、爱睡觉；累了也更容易睡。"""
        stats = self.model.stats
        b = self.pet.behavior
        b.speed_scale = stats.efficiency
        b.sleep_after = Behavior.SLEEP_AFTER / (3 if stats.tired or self.sick else 1)

    def _report(self, events: list[Event]):
        if not events:
            return
        if any(e.kind == "played" for e in events) and self._playing_at:
            self.pet.companion.on_interact(C.PLAYS[self._playing_at].affection)
        text = "\n".join(e.text for e in events[-3:])
        kinds = {e.kind for e in events}
        if kinds & IMPORTANT:
            self.pet.notify([text])  # 小猫隐藏时改发系统通知
        else:
            self.pet.say(text)
        if "graduate" in kinds:
            self.pet.behavior.celebrate()
            self.pet.emit_particles("star", 8)
        elif kinds & {"lesson", "course", "cured"}:
            self.pet.emit_particles("star", 3)
        elif kinds & {"paid", "played"}:
            self.pet.emit_particles("heart", 3)
        self.pet.status_changed.emit()
        self.pet.save()

    def _activity_changed(self):
        self.pet._apply_mode()
        self.pet._sync()
        self.pet.status_changed.emit()

    # ---- 上课与打工 ----

    def _prepare(self) -> str | None:
        """开始之前：收起道具、离开窗口侧边、叫醒。"""
        pet = self.pet
        if pet.behavior.state in (State.DRAG, State.FALL, State.JUMP):
            return "等它站稳再开始"
        pet._put_away_toys()
        if pet.link.anchor is not None and pet.link.anchor.is_side:
            pet.link.detach()
        pet.behavior.wake()
        return None

    def _started(self, message: str):
        events = self.model.drain()
        self._activity_changed()
        self.refresh_tag()
        if events:  # 换课或换班时，上一个班的工资要说一声
            self._report(events)
        else:
            self.pet.say(message, ms=2200)
        self.pet.save()

    def start_class(self, course: str, continuous: bool = False, auto: bool = False) -> str | None:
        error = self.model.class_blocked(course) or self._prepare()
        if error:
            return error
        stage = self.model.stage_of(course)
        self.model.start_class(course, continuous=continuous, auto=auto)
        self._started(f"上课啦：{stage.name}{C.COURSES[course].name}")
        return None

    def start_work(self, job: str) -> str | None:
        error = self.model.job_blocked(job) or self._prepare()
        if error:
            return error
        self.model.start_work(job)
        self._started(f"去当{C.JOBS[job].name}啦，挣钱买罐头！")
        return None

    def start_play(self, play: str) -> str | None:
        error = self.model.play_blocked(play) or self._prepare()
        if error:
            return error
        self.model.start_play(play)
        self._started(f"出发，{C.PLAYS[play].name}去～")
        return None

    def stop(self):
        if not self.busy:
            return
        playing = self.model.activity.kind == "play"
        self.model.stop()
        events = self.model.drain()
        self._activity_changed()
        self.refresh_tag()
        if events:
            self._report(events)
        else:
            self.pet.say("玩够啦，回家～" if playing else "先下课啦，进度给你留着", ms=2200)
            self.pet.save()

    def chatter(self) -> str:
        act = self.model.activity
        if act.kind == "play":
            return C.PLAYS[act.key].line
        return self.pet.companion.lines.pick(STUDY_LINES if act.kind == "class" else WORK_LINES)

    # ---- 商店与仓库 ----

    def buy(self, item: str, count: int = 1) -> str | None:
        error = self.model.buy(item, count)
        if not error:
            self.pet.status_changed.emit()
            self.pet.save()
        return error

    def use(self, item: str) -> str | None:
        pet = self.pet
        if item == "yogurt":
            return pet.toggle_yogurt()  # 碗已经端出来时就是收起
        was_sick = self.sick
        error = self.model.use(item)
        if error:
            return error
        info = C.ITEMS[item]
        if info.kind == "food":
            line = pet.companion.feed(item, info.affection)
        else:
            pet.companion.on_interact(info.affection)
            line = pet.companion.lines.pick(COMFORT_LINES if info.kind == "comfort" else MEDICINE_LINES)
        if was_sick and not self.sick:
            line = "病好啦，谢谢你照顾我！"
        pet.behavior.celebrate()
        pet.sound.play("feed")
        pet.emit_particles("heart", 5 if info.price >= 10 else 3)
        pet.say(line, ms=3000)
        self.apply_condition()
        self.refresh_tag()
        pet.status_changed.emit()
        pet.save()
        return None

    # ---- 每日奖励与番茄钟 ----

    def sign_in(self) -> str | None:
        coins = self.model.sign_in()
        if not coins:
            return "今天已经签过到啦"
        self.pet.say(f"签到成功，元宝 +{coins}", ms=2200)
        self.pet.status_changed.emit()
        self.pet.save()
        return None

    def on_focus_start(self):
        """番茄钟开始时，空着的小猫也去上课陪着你。"""
        if self.busy:
            return
        course = self.model.auto_course()
        if course:
            self.start_class(course, continuous=True, auto=True)

    def on_focus_end(self, completed: bool) -> int:
        """结束跟着番茄钟开始的课；完整专注完返回奖励的元宝。"""
        if self.busy and self.model.activity.auto:
            self.model.stop()
            self._report(self.model.drain())
            self._activity_changed()
            self.refresh_tag()
        return self.model.pomodoro_reward() if completed else 0

    # ---- 桌面表现 ----

    def prop(self) -> str | None:
        act = self.model.activity
        if act is None or self.paused or self.pet.behavior.state not in PROP_STATES:
            return None
        if act.kind == "play":
            return act.key
        return "book" if act.kind == "class" else C.JOBS[act.key].prop

    def activity_label(self) -> str:
        act = self.model.activity
        if act is None:
            return "空闲"
        if act.kind == "work":
            return f"打工·{C.JOBS[act.key].name}"
        if act.kind == "play":
            return C.PLAYS[act.key].name
        stage = self.model.stage_of(act.key)
        return f"{stage.name if stage else ''}{C.COURSES[act.key].name}课"

    def activity_detail(self) -> str:
        if not self.busy:
            return "空闲"
        if self.paused:
            return f"{self.activity_label()} · 暂停中"
        _, remaining = self.model.progress()
        return f"{self.activity_label()} · 还剩 {math.ceil(remaining / 60)} 分钟"

    def refresh_tag(self):
        tag, pet = self.tag, self.pet
        if not pet.window.isVisible() or not (self.busy or self.sick):
            tag.hide()
            return
        if self.busy:
            fraction, _ = self.model.progress()
            text = self.activity_detail() + (f" · {SICK_NAMES[self.model.stats.sick]}" if self.sick else "")
            tag.set_content(text, fraction, alert=self.sick)
        else:
            text = "感冒了，要吃药" if self.model.stats.sick == 1 else "病得很重，要吃特效药"
            tag.set_content(text, None, alert=True)
        self.follow_tag()
        if not tag.isVisible():
            tag.show()

    def follow_tag(self):
        self.tag.follow(self.pet.pet_visual_rect(), self.pet._screen.availableGeometry())
