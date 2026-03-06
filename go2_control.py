#!/usr/bin/env python3
import os
import subprocess
import time
import tkinter as tk
from dataclasses import dataclass, field
from tkinter import messagebox, ttk


@dataclass
class AppConfig:
    setup_script: str = "/home/jnu/unitree_ros2/setup.sh"
    topic_name: str = "/wirelesscontroller"
    msg_type: str = "unitree_go/msg/WirelessController"
    default_speed: float = 0.5
    max_speed: float = 3.7
    debounce_sec: float = 0.15
    publish_rate_hz: int = 10

    def validate_environment(self) -> tuple[bool, str]:
        if not os.path.exists(self.setup_script):
            return False, f"setup.sh not found: {self.setup_script}"
        if not os.access(self.setup_script, os.R_OK):
            return False, f"setup.sh is not readable: {self.setup_script}"
        return True, "Environment check passed"


@dataclass
class ControllerState:
    current_speed: float
    is_emergency_stop: bool = False
    last_command_at: float = 0.0
    active_processes: list[subprocess.Popen] = field(default_factory=list)

    def set_speed(self, speed: float) -> None:
        self.current_speed = speed

    def mark_command_sent(self) -> None:
        self.last_command_at = time.monotonic()

    def clear_terminated_processes(self) -> None:
        self.active_processes = [p for p in self.active_processes if p.poll() is None]


class CommandBuilder:
    def __init__(self, config: AppConfig):
        self.config = config

    def _norm(self, value: float) -> float:
        capped = max(-self.config.max_speed, min(self.config.max_speed, value))
        return capped / self.config.max_speed

    def build_motion_cmd(
        self,
        linear_x: float = 0.0,
        linear_y: float = 0.0,
        yaw: float = 0.0,
        pitch: float = 0.0,
        keys: int = 0,
    ) -> str:
        lx = self._norm(linear_y)
        ly = self._norm(linear_x)
        rx = self._norm(-yaw)
        ry = self._norm(pitch)
        payload = f"'{{lx: {lx}, ly: {ly}, rx: {rx}, ry: {ry}, keys: {int(keys)}}}'"
        return (
            f"source {self.config.setup_script} && "
            f"ros2 topic pub {self.config.topic_name} {self.config.msg_type} "
            f"{payload} -r {self.config.publish_rate_hz}"
        )

    def build_action_cmd(self, keys: int) -> str:
        payload = f"'{{lx: 0.0, ly: 0.0, rx: 0.0, ry: 0.0, keys: {int(keys)}}}'"
        return (
            f"source {self.config.setup_script} && "
            f"ros2 topic pub {self.config.topic_name} {self.config.msg_type} "
            f"{payload} -1"
        )

    def build_stop_cmd(self) -> str:
        payload = "'{lx: 0.0, ly: 0.0, rx: 0.0, ry: 0.0, keys: 0}'"
        return (
            f"source {self.config.setup_script} && "
            f"ros2 topic pub {self.config.topic_name} {self.config.msg_type} "
            f"{payload} -r {self.config.publish_rate_hz} --times 3"
        )


class CommandRunner:
    def __init__(self, state: ControllerState, dry_run: tk.BooleanVar):
        self.state = state
        self.dry_run = dry_run

    def run_async(self, cmd: str) -> tuple[bool, str]:
        self.state.clear_terminated_processes()
        if self.dry_run.get():
            print(f"[DRY-RUN] {cmd}")
            return True, "DRY-RUN: command printed"
        try:
            proc = subprocess.Popen(
                cmd,
                shell=True,
                executable="/bin/bash",
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            self.state.active_processes.append(proc)
            return True, "Command started"
        except Exception as exc:
            return False, f"Failed to start command: {exc}"

    def terminate_all_publishers(self) -> None:
        self.state.clear_terminated_processes()
        for proc in self.state.active_processes:
            if proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass
        self.state.clear_terminated_processes()


class Go2ControllerUI:
    # ACTION_KEYS = {
    #     "Stand": 1056,
    #     "Sit": 513,
    #     "Shake": 528,
    # }

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Go2 GUI Controller")
        self.root.geometry("520x420")

        self.config = AppConfig()
        self.state = ControllerState(current_speed=self.config.default_speed)
        self.dry_run = tk.BooleanVar(value=True)

        self.builder = CommandBuilder(self.config)
        self.runner = CommandRunner(self.state, self.dry_run)

        self.status_var = tk.StringVar(value="Ready")
        self.speed_var = tk.StringVar(value=f"{self.config.default_speed:.2f}")

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._validate_on_start()

    def _build_ui(self) -> None:
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill=tk.BOTH, expand=True)

        speed_frame = ttk.LabelFrame(main, text="Speed")
        speed_frame.pack(fill=tk.X, pady=6)
        speed_row = ttk.Frame(speed_frame)
        speed_row.pack(fill=tk.X, padx=8, pady=8)
        ttk.Label(speed_row, text="Speed:").pack(side=tk.LEFT)
        speed_entry = ttk.Entry(speed_row, textvariable=self.speed_var, width=10)
        speed_entry.pack(side=tk.LEFT, padx=8)
        speed_entry.bind("<Return>", lambda _event: self._apply_speed_from_input())
        ttk.Button(speed_row, text="Apply", command=self._apply_speed_from_input).pack(side=tk.LEFT)
        ttk.Label(
            speed_frame,
            text=f"Allowed range: 0.0 ~ {self.config.max_speed:.1f}",
        ).pack(anchor=tk.W, padx=8, pady=(0, 8))

        opt_frame = ttk.Frame(main)
        opt_frame.pack(fill=tk.X, pady=4)
        ttk.Label(opt_frame, text="Move mode: press direction, then Stop").pack(side=tk.LEFT)
        ttk.Checkbutton(opt_frame, text="Dry Run", variable=self.dry_run).pack(side=tk.RIGHT)

        move_frame = ttk.LabelFrame(main, text="Direction")
        move_frame.pack(fill=tk.X, pady=6)
        btn_cfg = {"width": 10}
        ttk.Button(move_frame, text="Forward", command=self.move_forward, **btn_cfg).grid(row=0, column=1, padx=4, pady=4)
        ttk.Button(move_frame, text="Left", command=self.move_left, **btn_cfg).grid(row=1, column=0, padx=4, pady=4)
        ttk.Button(move_frame, text="Stop", command=self.stop_now, **btn_cfg).grid(row=1, column=1, padx=4, pady=4)
        ttk.Button(move_frame, text="Right", command=self.move_right, **btn_cfg).grid(row=1, column=2, padx=4, pady=4)
        ttk.Button(move_frame, text="Backward", command=self.move_backward, **btn_cfg).grid(row=2, column=1, padx=4, pady=4)
        ttk.Button(move_frame, text="Turn Left", command=self.turn_left, **btn_cfg).grid(row=3, column=0, padx=4, pady=4)
        ttk.Button(move_frame, text="Turn Right", command=self.turn_right, **btn_cfg).grid(row=3, column=2, padx=4, pady=4)

        # action_frame = ttk.LabelFrame(main, text="Actions")
        # action_frame.pack(fill=tk.X, pady=6)
        # for idx, name in enumerate(self.ACTION_KEYS):
        #     ttk.Button(
        #         action_frame,
        #         text=name,
        #         command=lambda n=name: self.action(n),
        #         width=12,
        #     ).grid(row=0, column=idx, padx=6, pady=8)

        status = ttk.Label(main, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W)
        status.pack(fill=tk.X, pady=(8, 0))

    def _apply_speed_from_input(self) -> bool:
        raw = self.speed_var.get().strip()
        try:
            speed = float(raw)
        except ValueError:
            self._set_status(f"Invalid speed input: {raw}")
            return False

        if speed < 0:
            speed = 0.0
        elif speed > self.config.max_speed:
            speed = self.config.max_speed

        self.state.set_speed(speed)
        self.speed_var.set(f"{speed:.2f}")
        self._set_status(f"Speed set to {speed:.2f}")
        return True

    def _validate_on_start(self) -> None:
        ok, msg = self.config.validate_environment()
        if ok:
            self._set_status(msg)
        else:
            self._set_status(msg)
            messagebox.showwarning("Environment Check", msg)

    def _can_send(self) -> bool:
        now = time.monotonic()
        if now - self.state.last_command_at < self.config.debounce_sec:
            return False
        self.state.mark_command_sent()
        return True

    def _set_status(self, text: str) -> None:
        self.status_var.set(text)
        print(f"[INFO] {text}")

    def _send_motion(self, linear_x: float, linear_y: float, yaw: float, pitch: float) -> None:
        if not self._apply_speed_from_input():
            return
        if not self._can_send():
            self._set_status("Debounced: duplicate command ignored")
            return
        self.state.is_emergency_stop = False
        cmd = self.builder.build_motion_cmd(
            linear_x=linear_x,
            linear_y=linear_y,
            yaw=yaw,
            pitch=pitch,
            keys=0,
        )
        self.runner.terminate_all_publishers()
        ok, msg = self.runner.run_async(cmd)
        self._set_status(msg if ok else f"Error: {msg}")

    def move_forward(self) -> None:
        self._send_motion(linear_x=self.state.current_speed, linear_y=0.0, yaw=0.0, pitch=0.0)

    def move_backward(self) -> None:
        self._send_motion(linear_x=-self.state.current_speed, linear_y=0.0, yaw=0.0, pitch=0.0)

    def move_left(self) -> None:
        self._send_motion(linear_x=0.0, linear_y=-self.state.current_speed, yaw=0.0, pitch=0.0)

    def move_right(self) -> None:
        self._send_motion(linear_x=0.0, linear_y=self.state.current_speed, yaw=0.0, pitch=0.0)

    def turn_left(self) -> None:
        self._send_motion(linear_x=0.0, linear_y=0.0, yaw=self.state.current_speed, pitch=0.0)

    def turn_right(self) -> None:
        self._send_motion(linear_x=0.0, linear_y=0.0, yaw=-self.state.current_speed, pitch=0.0)

    # def action(self, name: str) -> None:
    #     if not self._can_send():
    #         self._set_status("Debounced: duplicate command ignored")
    #         return
    #     self.runner.terminate_all_publishers()
    #     stop_cmd = self.builder.build_stop_cmd()
    #     self.runner.run_async(stop_cmd)
    #
    #     cmd = self.builder.build_action_cmd(self.ACTION_KEYS[name])
    #     ok, msg = self.runner.run_async(cmd)
    #     self._set_status(f"{name}: {msg}" if ok else f"Error: {msg}")

    def stop_now(self) -> None:
        if not self._can_send():
            self._set_status("Debounced: duplicate command ignored")
            return
        self.state.is_emergency_stop = True
        self.runner.terminate_all_publishers()
        ok, msg = self.runner.run_async(self.builder.build_stop_cmd())
        self._set_status("Stopped" if ok else f"Error: {msg}")

    def on_close(self) -> None:
        self.runner.terminate_all_publishers()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    Go2ControllerUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
