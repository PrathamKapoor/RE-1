    def test_live_milestone_does_not_write_baseline_or_flush(self):
        holder, sandbox, platform, attempts, evidence, inputs, capture, telemetry = self.make()
        with holder[0]:
            write_checkpoint(sandbox, base_state())
            platform.key_effect = lambda code, pressed: write_checkpoint(sandbox, base_state()) if pressed else None
            milestone = Milestone(
                "live-observation", (Step("tap", 0x45, "advance live sample"),
                                      Step("capture", "live.png", "live capture"),),
                lambda before, after: before == after, "Live state without a save",
                baseline=False, flush=False, live=True)
            outcome = run_milestone(milestone, inputs, capture, telemetry,
                                    attempts, evidence, sleeper=lambda _: None)
            self.assertTrue(outcome["pass"])
            self.assertNotEqual(outcome["before_path"], outcome["telemetry"]["path"])
            self.assertFalse(any(a["label"].startswith("F5") for a in attempts.attempts))
