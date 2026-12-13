    def test_movie_mode_writes_into_the_owned_run_at_real_time_cap(self):
        platform = FakePlatform()
        runner = self.runner(platform)
        runner.movie = True
        report = runner.run([])
        argv = report["launch_argv"]
        movie = Path(argv[argv.index("--write-movie") + 1])
        self.assertEqual(movie.parent, Path(report["sandbox"]["evidence"]))
        self.assertEqual(movie.suffix, ".avi")
        self.assertEqual(argv[argv.index("--fixed-fps") + 1], "60")
        self.assertEqual(argv[argv.index("--max-fps") + 1], "60")

    def test_wall_clock_performance_is_attached_to_the_same_run(self):
        platform = FakePlatform()
        runner = self.runner(platform)
        runner.live_telemetry = True

        def write_performance(event):
            if event[0] != "wm_close":
                return
            argv = platform.last_launch["argv"]
            directory = Path(argv[argv.index("--acceptance-telemetry") + 1])
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "performance.json").write_text(json.dumps({
                "average_fps": 58.5, "frame_time_p95_ms": 20.1,
                "frame_time_p99_ms": 31.2, "movie_fixed_simulation": False,
            }), encoding="utf-8")

        platform.hook = write_performance
        report = runner.run([])
        self.assertEqual(report["performance"]["average_fps"], 58.5)
        self.assertEqual(report["performance"]["frame_time_p99_ms"], 31.2)
        self.assertEqual(len(report["performance"]["sha256"]), 64)

    def test_initial_transient_focus_failure_uses_bounded_recovery(self):
        platform = FakePlatform()
        state = base_state()
        original = platform.set_foreground
        attempts = {"count": 0}

        def transient(hwnd):
            attempts["count"] += 1
            if attempts["count"] == 1:
                platform.foreground = None
                return False
            return original(hwnd)

        platform.set_foreground = transient

        def key_effect(code, pressed):
            if pressed and code == 0x45:
                state["acquired"]["fuse"] = True
            if pressed and code == 0x74:
                write_launched_checkpoint(platform, state)

        platform.key_effect = key_effect
        report = self.runner(platform).run([fuse_milestone(True)])
        self.assertTrue(report["passed"], json.dumps(report, indent=2)[:2000])
        self.assertGreaterEqual(attempts["count"], 2)
        self.assertTrue(any(item["restored"] for item in report["focus_recoveries"]))
