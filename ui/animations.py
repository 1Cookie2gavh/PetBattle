"""角色动作系统：QMovie 播放攻击/防御/蓄力帧，攻击时带冲过去再返回的位移。

三层兼容：
  1. 有对应 GIF（按当前宠物 stem 找 assets/pets/anim/{stem}_{action}.gif）→ 播 GIF；
  2. 没有 GIF → 对静态 png 用 QPropertyAnimation 生成程序化动作
     （攻击：前移+等比放大+抖动；防御：等比缩到 0.9 + 降透明；蓄力：等比放大 1.15 + 上下浮动）；
  3. 图片也加载失败 → 文字占位 + 简单闪烁，绝不崩溃。

v1.3.0 修复：所有程序化缩放都保持图片原始宽高比——位移只改 pos，
缩放时宽高乘同一个系数，动画的每一帧都不会把宠物图压扁或拉伸。

完成时机不看 GIF 的 finished 信号——很多 GIF（含本项目用 Pillow 生成的）
loop=0 表示无限循环，finished 永远不会触发。这里统一用 QTimer 驱动收尾，
并加一个看门狗定时器兜底，保证任何情况下 _busy 都会被复位，按钮不会锁死。
"""
from __future__ import annotations

import itertools

from PyQt6.QtCore import (
    QEasingCurve,
    QObject,
    QParallelAnimationGroup,
    QPauseAnimation,
    QPoint,
    QPropertyAnimation,
    QSequentialAnimationGroup,
    QSize,
    QTimer,
    Qt,
    pyqtSignal,
)
from PyQt6.QtGui import QColor, QMovie, QPixmap
from PyQt6.QtWidgets import QGraphicsColorizeEffect, QGraphicsOpacityEffect, QLabel

from game.pet_assets import animation_path, idle_gif_path


class PetAnimator(QObject):
    """管理一只宠物图片的动画播放。

    用法：
        animator = PetAnimator(pet_widget.image_label, side="A", parent=window)
        animator.set_pet_stem("pet_c")       # 切换宠物后告诉它用哪套 GIF
        animator.impact.connect(on_damage)   # 攻击打到对方时结算伤害
        animator.finished.connect(on_done)   # 全部表演结束，解锁按钮
        animator.play("attack", target=other_widget.image_label)
    """

    impact = pyqtSignal()
    finished = pyqtSignal()

    def __init__(self, label: QLabel, side: str, parent: QObject | None = None):
        super().__init__(parent)
        self.label = label
        self.side = str(side).upper()
        self._pet_stem: str | None = None
        self._static_pixmap: QPixmap | None = label.pixmap()
        self._static_text: str = label.text()
        self._movie: QMovie | None = None
        self._idle_movie: QMovie | None = None  # v1.4.0 待机循环 GIF
        self._group: QSequentialAnimationGroup | QParallelAnimationGroup | None = None
        self._animations: list[QPropertyAnimation] = []
        self._timers: list[QTimer] = []
        self._watchdog: QTimer | None = None
        self._flying: QLabel | None = None
        self._effects: list[QGraphicsOpacityEffect] = []
        self._pending = 0
        self._busy = False
        self._shutting_down = False
        try:
            label.destroyed.connect(self._on_label_destroyed)
        except (TypeError, RuntimeError):
            pass

    def _on_label_destroyed(self) -> None:
        """label 被销毁（关窗）：标记停机后停止，避免再启动待机 GIF。"""
        self._shutting_down = True
        self.stop()

    def is_busy(self) -> bool:
        return self._busy

    def set_pet_stem(self, stem: str | None) -> None:
        """切换宠物/自定义图片后调用：决定用哪套 GIF，并刷新静态图缓存。"""
        self._clear_idle_movie()
        self._pet_stem = stem or None
        self.refresh_static()
        self.start_idle()

    def refresh_static(self) -> None:
        """重新抓取当前 label 的静态图/文字（换宠物图后调用）。"""
        if self._busy:
            return
        # 待机 GIF 正在播放时 label.pixmap() 返回的是某一帧，
        # 先卸载 GIF 让 label 回到静态图再抓取。
        self._clear_idle_movie()
        pixmap = self.label.pixmap()
        if pixmap is not None and not pixmap.isNull():
            self._static_pixmap = QPixmap(pixmap)
        self._static_text = self.label.text()

    # ---------- 待机 GIF（v1.4.0） ----------

    def start_idle(self) -> None:
        """待机时循环播放 assets/pets/{stem}_idle.gif（呼吸起伏 + 眨眼）。

        内置 16 只宠物均有待机 GIF；自定义宠物没有则保留原静态图。
        动作播放期间（_busy）不启动，避免与动作 GIF 抢占同一个 label。
        """
        if self._busy or self._shutting_down:
            return
        self._clear_idle_movie()
        stem = self._pet_stem
        if not stem:
            return
        try:
            path = idle_gif_path(stem, self.side)  # v1.4.3：B 方方向性角色用镜像
            if not (path.is_file() and path.stat().st_size > 0):
                return
            # PyQt6: QMovie(fileName, format=..., parent=...) —— parent 必须按关键字传，
            # 否则 self 会被当成 format 参数导致 TypeError。
            movie = QMovie(str(path), parent=self)
            if not (movie.isValid() and movie.frameCount() > 1):
                movie.stop()
                return
            self.label.setMovie(movie)
            movie.start()
            self._idle_movie = movie
        except (OSError, ValueError, TypeError, RuntimeError):
            self._idle_movie = None

    def _clear_idle_movie(self) -> None:
        """停止并卸载待机 GIF，让 label 回到静态 pixmap。"""
        movie = self._idle_movie
        self._idle_movie = None
        if movie is None:
            return
        try:
            movie.stop()
        except (RuntimeError, TypeError):
            pass
        try:
            if self.label.movie() is movie:
                self.label.setMovie(None)
        except (RuntimeError, TypeError):
            pass

    # ---------- 对外接口 ----------

    def play(self, action: str, target: QLabel | None = None) -> None:
        """播放一次动作。action 取 attack / defend / charge。

        target 为对方图片 QLabel；只有 attack 且 target 非空才会位移。
        正在播放期间重复调用会被忽略，防止动画叠加。
        """
        if self._busy:
            return
        self._clear_idle_movie()  # v1.4.0：动作期间暂停待机 GIF
        self._busy = True
        self._pending = 0
        movie = self._make_movie(action)

        if action == "attack" and target is not None:
            self._play_attack(movie, target)
            watchdog_ms = 2600
        else:
            self._play_in_place(movie, action, 1100 if movie is None else 900)
            watchdog_ms = 2400

        self._watchdog = QTimer(self)
        self._watchdog.setSingleShot(True)
        self._watchdog.timeout.connect(self._finish)
        self._watchdog.start(watchdog_ms)

        if self._pending == 0:
            QTimer.singleShot(0, self._finish)

    def stop(self) -> None:
        """立即中断动画并恢复静态画面；关窗/重新开始时调用。"""
        self._clear_timers()
        self._clear_idle_movie()  # v1.4.0：强制停止时也卸载待机 GIF
        try:
            if self._movie is not None:
                self._movie.stop()
        except (RuntimeError, TypeError):
            pass
        self._movie = None

        for anim in list(self._animations):
            try:
                anim.stop()
            except (RuntimeError, TypeError):
                pass
        self._animations.clear()

        if self._group is not None:
            try:
                self._group.stop()
            except (RuntimeError, TypeError):
                pass
        self._group = None

        self._clear_flying()
        self._restore_static()

        was_busy = self._busy
        self._pending = 0
        self._busy = False
        if was_busy:
            try:
                self.finished.emit()
            except RuntimeError:
                pass
        # v1.4.0：重新开始/超时中断后回到待机动画（关窗时 _shutting_down 已置位，会跳过）
        self.start_idle()

    # ---------- 素材与播放 ----------

    def _make_movie(self, action: str) -> QMovie | None:
        """按当前宠物 stem 找 GIF；找不到返回 None（走程序化动画）。"""
        key = (self._pet_stem or self.side.lower())
        try:
            # v1.4.3：B 方方向性角色用镜像动作 GIF（非方向性角色 display_stem 原样返回）
            path = animation_path(action, key, self.side)
            if path.is_file() and path.stat().st_size > 0:
                movie = QMovie(str(path))
                if movie.isValid() and movie.frameCount() > 1:
                    self._arm_single_play(movie)
                    return movie
        except (OSError, ValueError, TypeError):
            pass
        return None

    def _arm_single_play(self, movie: QMovie) -> None:
        """播到最后一帧就暂停，防止 GIF 无限循环反复播放。"""
        try:
            last = movie.frameCount() - 1

            def on_frame(n: int, _m=movie, _last=last) -> None:
                if n >= _last:
                    try:
                        _m.setPaused(True)
                    except (RuntimeError, TypeError, AttributeError):
                        pass

            movie.frameChanged.connect(on_frame)
        except (RuntimeError, TypeError):
            pass

    def _make_timer(self, callback, interval: int) -> None:
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(callback)
        timer.start(interval)
        self._timers.append(timer)

    def _clear_timers(self) -> None:
        if self._watchdog is not None:
            try:
                self._watchdog.stop()
            except RuntimeError:
                pass
            self._watchdog = None
        for timer in list(self._timers):
            try:
                timer.stop()
            except RuntimeError:
                pass
        self._timers.clear()

    # ---------- 等比缩放辅助 ----------

    @staticmethod
    def _fit_size(pixmap: QPixmap | None, bounds: QSize) -> QSize:
        """按图片原始宽高比，在 bounds 内求一个不变形的尺寸。

        setScaledContents(True) 会把图片拉伸到 label 的当前 size；只有 label
        自身宽高比与图片一致，缩放动画的每一帧才不会压扁/拉伸。
        """
        if pixmap is None or pixmap.isNull() or bounds.isEmpty():
            return bounds
        pw, ph = pixmap.width(), pixmap.height()
        if pw <= 0 or ph <= 0:
            return bounds
        factor = min(bounds.width() / pw, bounds.height() / ph)
        return QSize(max(1, round(pw * factor)), max(1, round(ph * factor)))

    @staticmethod
    def _scaled_size(base: QSize, factor: float) -> QSize:
        """宽高同时乘同一个系数，保证每一帧宽高比与 base 完全一致。"""
        return QSize(max(1, round(base.width() * factor)),
                     max(1, round(base.height() * factor)))

    # ---------- 程序化动画 ----------

    def _prepare_fly(self) -> QLabel:
        """创建一个浮在窗口上的临时 QLabel（用静态图，开启等比缩放）。"""
        window = self.label.window()
        start = window.mapFromGlobal(self.label.mapToGlobal(QPoint(0, 0))) if window else QPoint(0, 0)
        fly = QLabel(window)
        fly.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        fly.setAlignment(Qt.AlignmentFlag.AlignCenter)
        fly.setScaledContents(True)  # 让 size 动画真正缩放图片

        pixmap = self._static_pixmap
        if pixmap is not None and not pixmap.isNull():
            # 先按图片原始宽高比修正尺寸，避免 setScaledContents 拉伸变形
            fly.resize(self._fit_size(pixmap, self.label.size()))
            fly.setPixmap(QPixmap(pixmap))
        else:
            fly.resize(self.label.size())
            fly.setText(self._static_text or "🐾")
        fly.move(start)
        fly.show()
        fly.raise_()
        self._flying = fly
        try:
            self.label.setVisible(False)
        except RuntimeError:
            pass
        return fly

    def _scale_animation(self, target: QLabel, factor: float, duration: int,
                         middle: float = 1.0) -> QPropertyAnimation:
        """以控件中心为基准做等比缩放动画（宽高乘同一系数）。"""
        base = target.size()
        anim = QPropertyAnimation(target, b"size", self)
        anim.setDuration(duration)
        anim.setStartValue(base)
        anim.setKeyValueAt(0.5, self._scaled_size(base, middle))
        anim.setEndValue(self._scaled_size(base, factor))
        return anim

    def _opacity_animation(self, target: QLabel, low: float,
                           duration: int) -> QPropertyAnimation:
        effect = QGraphicsOpacityEffect(target)
        target.setGraphicsEffect(effect)
        self._effects.append(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(duration)
        anim.setStartValue(1.0)
        anim.setKeyValueAt(0.5, low)
        anim.setEndValue(1.0)
        return anim

    def _play_in_place(self, movie: QMovie | None, action: str,
                       duration: int) -> None:
        """原地播放（防御/蓄力）。有 GIF 播 GIF，否则程序化动作。"""
        if movie is not None:
            self._movie = movie
            self.label.setMovie(movie)
            movie.start()
            self._pending += 1
            self._make_timer(self._on_movie_done, duration)
            return

        # 无 GIF：程序化兜底
        fly = self._prepare_fly()
        base = fly.size()
        group = QParallelAnimationGroup(self)

        size = QPropertyAnimation(fly, b"size", self)
        size.setDuration(duration)
        size.setStartValue(base)

        if action == "defend":
            # 等比缩小到 0.9 + 短暂降低透明度
            size.setKeyValueAt(0.45, self._scaled_size(base, 0.9))
            size.setEndValue(base)
            group.addAnimation(size)
            group.addAnimation(self._opacity_animation(fly, 0.5, duration))
        elif action == "charge":
            # 等比放大到 1.15 + 上下浮动（浮动只改 pos，不改 size）
            size.setKeyValueAt(0.5, self._scaled_size(base, 1.15))
            size.setEndValue(base)
            group.addAnimation(size)
            pos = QPropertyAnimation(fly, b"pos", self)
            pos.setDuration(duration)
            pos.setStartValue(fly.pos())
            pos.setKeyValueAt(0.25, fly.pos() + QPoint(0, -10))
            pos.setKeyValueAt(0.75, fly.pos() + QPoint(0, 10))
            pos.setEndValue(fly.pos())
            group.addAnimation(pos)
        else:
            # 兜底：普通原地闪烁
            size.setEndValue(base)
            group.addAnimation(size)
            group.addAnimation(self._opacity_animation(fly, 0.4, duration))

        group.finished.connect(self._on_group_done)
        group.start()
        self._group = group
        self._pending += 1

    def _play_attack(self, movie: QMovie | None, target: QLabel) -> None:
        """播放攻击帧，同时把图片从自己位置移动到对方旁边再移回。

        位移一律用 pos 动画；只有缩放用 size 动画且宽高乘同一个系数，
        因此任何一帧都保持宠物图的原始宽高比。
        """
        window = self.label.window()
        if window is None:
            self._play_in_place(movie, "attack", 800)
            return

        start = window.mapFromGlobal(self.label.mapToGlobal(QPoint(0, 0)))
        dest = window.mapFromGlobal(target.mapToGlobal(QPoint(0, 0)))
        delta_x = dest.x() - start.x()
        delta_y = dest.y() - start.y() - 18  # 轻微向上偏移，模拟“跳过去”
        near = QPoint(start.x() + delta_x, start.y() + delta_y)

        fly = QLabel(window)
        fly.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        fly.setAlignment(Qt.AlignmentFlag.AlignCenter)
        fly.setScaledContents(True)

        # 初始尺寸就按原始图片比例裁剪，避免第一帧就被拉伸
        base = self._fit_size(self._static_pixmap, self.label.size())
        fly.resize(base)
        fly.move(start)

        if movie is not None:
            self._movie = movie
            fly.setMovie(movie)
            movie.start()
            frame = movie.currentPixmap()
            if not frame.isNull():
                fly.resize(self._fit_size(frame, self.label.size()))
        else:
            pixmap = self._static_pixmap
            if pixmap is not None and not pixmap.isNull():
                fly.setPixmap(QPixmap(pixmap))
            else:
                fly.setText("⚔️")

        fly.show()
        fly.raise_()
        self._flying = fly
        try:
            self.label.setVisible(False)
        except RuntimeError:
            pass

        out = QPropertyAnimation(fly, b"pos", self)
        out.setDuration(420)
        out.setStartValue(start)
        if movie is None:
            # 程序化攻击：前移过程中左右抖动（用 pos 关键帧实现）
            out.setKeyValueAt(0.25, QPoint(start.x() + int(delta_x * 0.35),
                                           start.y() + int(delta_y * 0.35) - 8))
            out.setKeyValueAt(0.5, QPoint(start.x() + int(delta_x * 0.6),
                                          start.y() + int(delta_y * 0.6) + 7))
            out.setKeyValueAt(0.75, QPoint(start.x() + int(delta_x * 0.85),
                                           start.y() + int(delta_y * 0.85) - 5))
        out.setEndValue(near)
        out.setEasingCurve(QEasingCurve.Type.OutCubic)
        out.finished.connect(self.impact.emit)  # 到位即结算伤害

        hold = QPauseAnimation(140)

        back = QPropertyAnimation(fly, b"pos", self)
        back.setDuration(480)
        back.setStartValue(near)
        back.setEndValue(start)
        back.setEasingCurve(QEasingCurve.Type.OutCubic)

        move = QSequentialAnimationGroup(self)
        move.addAnimation(out)
        move.addAnimation(hold)
        move.addAnimation(back)

        # 没有 GIF 时叠加“轻微等比放大再还原”的缩放效果
        group: QSequentialAnimationGroup | QParallelAnimationGroup = move
        if movie is None:
            scale_base = fly.size()
            scale = QPropertyAnimation(fly, b"size", self)
            scale.setDuration(1040)
            scale.setStartValue(scale_base)
            scale.setKeyValueAt(0.5, self._scaled_size(scale_base, 1.08))
            scale.setEndValue(scale_base)
            parallel = QParallelAnimationGroup(self)
            parallel.addAnimation(move)
            parallel.addAnimation(scale)
            group = parallel

        group.finished.connect(self._on_group_done)
        group.start()
        self._group = group
        self._pending += 1

    # ---------- 收尾（全部幂等） ----------

    def _on_movie_done(self) -> None:
        self._one_done()

    def _on_group_done(self) -> None:
        self._one_done()

    def _one_done(self) -> None:
        self._pending = max(0, self._pending - 1)
        if self._pending == 0:
            self._finish()

    def _finish(self) -> None:
        if not self._busy:
            return
        self._clear_timers()
        self._clear_flying()
        self._restore_static()
        self._pending = 0
        self._busy = False
        self.start_idle()  # v1.4.0：动作结束恢复待机 GIF
        try:
            self.finished.emit()
        except RuntimeError:
            pass

    def _clear_flying(self) -> None:
        if self._flying is not None:
            fly = self._flying
            self._flying = None
            try:
                fly.hide()
                fly.deleteLater()
            except RuntimeError:
                pass
        for effect in list(self._effects):
            try:
                effect.setEnabled(False)
            except RuntimeError:
                pass
        self._effects.clear()
        try:
            self.label.setVisible(True)
        except RuntimeError:
            pass

    def _restore_static(self) -> None:
        try:
            if self._movie is not None:
                self._movie.stop()
        except (RuntimeError, TypeError):
            pass
        self._movie = None
        try:
            pixmap = self._static_pixmap
            if pixmap is not None and not pixmap.isNull():
                self.label.setPixmap(QPixmap(pixmap))
            else:
                self.label.setText(self._static_text)
        except RuntimeError:
            pass


# ---------- 伤害飘字 / 受击闪烁（v1.2.0 新增，v1.3.0 防重叠） ----------

# 每次调用递增，用来把同时出现的多个飘字错开（线程安全的单调计数器）。
_float_counter = itertools.count()


def effect_style(kind: str, amount: int, correct, defended: bool) -> tuple[str, str]:
    """按效果返回 (飘字文本, 颜色)。

    - 答对伤害：金色 "-N"；答错减半：灰色 "-N 减半"；
    - 防御减伤：蓝色 "-N"；回血：绿色 "+N"；自伤（狂暴）：红色 "-N"。
    """
    amount = abs(int(amount))
    if kind == "heal":
        return f"+{amount}", "#4caf50"
    if kind == "selfdamage":
        return f"-{amount}", "#e53935"
    # damage
    if defended:
        return f"-{amount}", "#42a5f5"
    if correct is False:
        return f"-{amount} 减半", "#9e9e9e"
    return f"-{amount}", "#ffd54f"


def show_damage_float(label: QLabel, text: str, color: str, parent=None) -> None:
    """在 label（宠物图）上方生成一个向上飘动并淡出的数字标签。

    多次连续调用会按内部计数器把水平起始位置左右错开（-36 / 0 / +36 px），
    并微调上升距离与时长，避免扣血/回血飘字同时出现时互相遮挡。
    动画结束自动 deleteLater，不残留控件；纯装饰，不影响按钮锁（按钮锁由
    动作动画 PetAnimator 负责）。
    """
    window = label.window()
    if window is None:
        return

    count = next(_float_counter)
    lane = count % 3
    x_shift = (-36, 0, 36)[lane]
    rise = 70 + (count % 2) * 12          # 70 / 82 px
    duration = 900 + lane * 80            # 900 / 980 / 1060 ms
    y_shift = (count // 3 % 2) * 10       # 同 lane 再来时起始高度也错开

    start = window.mapFromGlobal(label.mapToGlobal(QPoint(0, 0)))
    start = QPoint(start.x() + label.width() // 2 - 30 + x_shift,
                   start.y() - y_shift)

    float_label = QLabel(text, window)
    float_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    float_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    float_label.setStyleSheet(
        f"QLabel {{ color: {color}; font-size: 22px; font-weight: bold; "
        f"background: transparent; }}"
    )
    float_label.resize(80, 40)
    float_label.move(start)
    float_label.show()
    float_label.raise_()

    opacity = QGraphicsOpacityEffect(float_label)
    float_label.setGraphicsEffect(opacity)

    pos = QPropertyAnimation(float_label, b"pos", float_label)
    pos.setDuration(duration)
    pos.setStartValue(start)
    pos.setEndValue(QPoint(start.x(), start.y() - rise))
    pos.setEasingCurve(QEasingCurve.Type.OutCubic)

    fade = QPropertyAnimation(opacity, b"opacity", float_label)
    fade.setDuration(duration)
    fade.setStartValue(1.0)
    fade.setEndValue(0.0)

    group = QParallelAnimationGroup(float_label)
    group.addAnimation(pos)
    group.addAnimation(fade)
    group.finished.connect(lambda: (float_label.hide(), float_label.deleteLater()))
    group.start()


def flash_label(label: QLabel, color: str = "#ff5252") -> None:
    """让 label 短暂渲染成高亮色（模拟受击闪烁），结束自动复原。"""
    effect = QGraphicsColorizeEffect(label)
    effect.setColor(QColor(color))
    effect.setStrength(0.0)
    label.setGraphicsEffect(effect)

    flash = QPropertyAnimation(effect, b"strength", label)
    flash.setDuration(160)
    flash.setStartValue(0.0)
    flash.setKeyValueAt(0.5, 0.8)
    flash.setEndValue(0.0)
    flash.finished.connect(lambda: (effect.setEnabled(False),
                                    label.setGraphicsEffect(None)))
    flash.start()
