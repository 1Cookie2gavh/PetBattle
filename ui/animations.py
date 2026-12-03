"""角色动作系统：QMovie 播放攻击/防御/蓄力帧，攻击时带冲过去再返回的位移。

完成时机不看 GIF 的 finished 信号——很多 GIF（含本项目用 Pillow 生成的）
loop=0 表示无限循环，finished 永远不会触发。这里统一用 QTimer 驱动收尾，
并加一个看门狗定时器兜底，保证任何情况下 _busy 都会被复位，按钮不会锁死。
"""
from __future__ import annotations

from PyQt6.QtCore import (
    QEasingCurve,
    QObject,
    QPauseAnimation,
    QPoint,
    QPropertyAnimation,
    QSequentialAnimationGroup,
    QTimer,
    Qt,
    pyqtSignal,
)
from PyQt6.QtGui import QMovie, QPixmap
from PyQt6.QtWidgets import QGraphicsOpacityEffect, QLabel

from game.config import resource_path


class PetAnimator(QObject):
    """管理一只宠物图片的动画播放。

    用法：
        animator = PetAnimator(pet_widget.image_label, side="A", parent=window)
        animator.impact.connect(on_damage)      # 攻击打到对方时结算伤害
        animator.finished.connect(on_done)      # 全部表演结束，解锁按钮
        animator.play("attack", target=other_widget.image_label)

    impact 只在攻击且提供了 target 时发出；防御/蓄力不位移也不发 impact。
    """

    impact = pyqtSignal()     # 冲到对方身边，此刻结算伤害
    finished = pyqtSignal()   # 本次表演全部结束

    def __init__(self, label: QLabel, side: str, parent: QObject | None = None):
        super().__init__(parent)
        self.label = label
        self.side = str(side).upper()
        self._static_pixmap: QPixmap | None = label.pixmap()
        self._static_text: str = label.text()
        self._movie: QMovie | None = None
        self._group: QSequentialAnimationGroup | None = None
        self._animations: list[QPropertyAnimation] = []
        self._timers: list[QTimer] = []
        self._watchdog: QTimer | None = None
        self._flying: QLabel | None = None
        self._effect: QGraphicsOpacityEffect | None = None
        self._pending = 0
        self._busy = False
        try:
            label.destroyed.connect(self.stop)
        except (TypeError, RuntimeError):
            pass

    def is_busy(self) -> bool:
        return self._busy

    # ---------- 对外接口 ----------

    def play(self, action: str, target: QLabel | None = None) -> None:
        """播放一次动作。action 取 attack / defend / charge。

        target 为对方图片 QLabel；只有 attack 且 target 非空才会位移。
        正在播放期间重复调用会被忽略，防止动画叠加。
        """
        if self._busy:
            return
        self._busy = True
        self._pending = 0
        movie = self._make_movie(action)

        if action == "attack" and target is not None:
            self._play_attack(movie, target)
            watchdog_ms = 2600
        else:
            self._play_in_place(movie, 800)
            watchdog_ms = 2000

        # 看门狗：万一某个信号/定时器丢失，也强制收尾，绝不让按钮永久锁死
        self._watchdog = QTimer(self)
        self._watchdog.setSingleShot(True)
        self._watchdog.timeout.connect(self._finish)
        self._watchdog.start(watchdog_ms)

        if self._pending == 0:
            QTimer.singleShot(0, self._finish)

    def stop(self) -> None:
        """立即中断动画并恢复静态画面；关窗/重新开始时调用。"""
        self._clear_timers()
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

    # ---------- 素材与播放 ----------

    def _make_movie(self, action: str) -> QMovie | None:
        """尝试加载 assets/animations/{action}_{side}.gif，失败返回 None。

        GIF 本身多为 loop=0（无限循环），这里通过 frameChanged 在最后一帧
        pause，让它只播一遍就停住，避免“反复播放”的观感；真正的收尾由定时器
        负责，不依赖 movie.finished（无限循环时该信号永不触发）。
        """
        path = resource_path(f"assets/animations/{action}_{self.side.lower()}.gif")
        try:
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
        """创建一次性定时器并登记，stop() 时可统一取消。"""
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

    def _play_in_place(self, movie: QMovie | None, duration: int) -> None:
        """原地播放（防御 / 蓄力，或没有可用 target 的攻击）。

        完成由 duration 后的定时器驱动，不依赖 movie.finished。
        """
        if movie is not None:
            self._movie = movie
            self.label.setMovie(movie)
            movie.start()
        self._pending += 1
        self._make_timer(self._on_movie_done, duration)

    def _play_attack(self, movie: QMovie | None, target: QLabel) -> None:
        """播放攻击帧，同时把图片从自己位置移动到对方旁边再移回。"""
        window = self.label.window()
        if window is None:
            self._play_in_place(movie, 800)
            return

        start = window.mapFromGlobal(self.label.mapToGlobal(QPoint(0, 0)))
        dest = window.mapFromGlobal(target.mapToGlobal(QPoint(0, 0)))
        delta_x = dest.x() - start.x()
        delta_y = dest.y() - start.y() - 18  # 轻微向上偏移，模拟“跳过去”
        near = QPoint(start.x() + delta_x, start.y() + delta_y)

        fly = QLabel(window)
        fly.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        fly.setAlignment(Qt.AlignmentFlag.AlignCenter)
        fly.resize(self.label.size())
        fly.move(start)
        if movie is not None:
            self._movie = movie
            fly.setMovie(movie)
            movie.start()
        else:
            pixmap = self._static_pixmap
            if pixmap is not None and not pixmap.isNull():
                fly.setPixmap(pixmap.scaledToHeight(
                    150, Qt.TransformationMode.SmoothTransformation))
            else:
                fly.setText("⚔️")
            self._flash(fly, 800)

        fly.show()
        fly.raise_()
        self._flying = fly
        self.label.setVisible(False)  # 原图隐藏，浮层代替它表演

        self._pending += 1
        out = QPropertyAnimation(fly, b"pos", self)
        out.setDuration(420)
        out.setStartValue(start)
        out.setEndValue(near)
        out.setEasingCurve(QEasingCurve.Type.OutCubic)
        out.finished.connect(self.impact.emit)  # 到位即结算伤害

        hold = QPauseAnimation(140)

        back = QPropertyAnimation(fly, b"pos", self)
        back.setDuration(480)
        back.setStartValue(near)
        back.setEndValue(start)
        back.setEasingCurve(QEasingCurve.Type.OutCubic)

        group = QSequentialAnimationGroup(self)
        group.addAnimation(out)
        group.addAnimation(hold)
        group.addAnimation(back)
        group.finished.connect(self._on_group_done)
        group.start()
        self._group = group

    def _flash(self, label: QLabel, duration: int) -> None:
        """素材缺失时的退路：透明度闪烁 + 静态图，不崩溃。"""
        self._pending += 1
        effect = QGraphicsOpacityEffect(label)
        label.setGraphicsEffect(effect)
        self._effect = effect
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(duration)
        anim.setStartValue(1.0)
        anim.setKeyValueAt(0.5, 0.25)
        anim.setEndValue(1.0)

        def done() -> None:
            try:
                label.setGraphicsEffect(None)
            except RuntimeError:
                pass
            if self._effect is effect:
                self._effect = None
            self._one_done()

        anim.finished.connect(done)
        self._animations.append(anim)
        anim.start()

    # ---------- 收尾（全部幂等） ----------

    def _on_movie_done(self) -> None:
        """原地播放的定时器到点。"""
        self._one_done()

    def _on_group_done(self) -> None:
        self._one_done()

    def _one_done(self) -> None:
        self._pending = max(0, self._pending - 1)
        if self._pending == 0:
            self._finish()

    def _finish(self) -> None:
        """统一收尾：幂等，重复调用只会生效一次。"""
        if not self._busy:
            return
        self._clear_timers()
        self._clear_flying()
        self._restore_static()
        self._pending = 0
        self._busy = False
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
        try:
            self.label.setVisible(True)
        except RuntimeError:
            pass

    def _restore_static(self) -> None:
        """清掉 QMovie 并把静态图片（或文字占位）还原到原标签。"""
        try:
            if self._movie is not None:
                self._movie.stop()
        except (RuntimeError, TypeError):
            pass
        self._movie = None
        try:
            pixmap = self._static_pixmap
            if pixmap is not None and not pixmap.isNull():
                self.label.setPixmap(pixmap)
            else:
                self.label.setText(self._static_text)
        except RuntimeError:
            pass
