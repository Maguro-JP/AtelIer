"""Exhausted automatic Pro quality checks must stop safely, not ask for a method."""
from unittest import TestCase, mock

from atelier.files import pause_keep
from atelier.ai import phases
from tests import test_pro_layers as helpers


class ProPauseWithoutFixMenu(TestCase):
    def setUp(self):
        harness=helpers.ProLayersWindowTest()
        self.addCleanup(harness.doCleanups)
        harness.setUp()
        self.h=harness
        self.w=harness.w
        self.enterContext(mock.patch.object(pause_keep, "ROOT", harness.d / "paused"))

    def exercise(self, way, *, final=False, recoverable=True):
        w=self.w
        w.settings.set("phase_way",way)
        marked=helpers.colored(3)
        self.h._ended_with(marked, working_preview=True)
        phase="仕上げ" if final else "清書"
        blocked={"phase":phase,"left":["指の線を確認できません"],"choices":
                 ["赤ペンで囲んで直す","作業を保留"] if final else
                 ["赤ペンで囲んで直す","構図から描き直す","このまま進む"],
                 "terminal_review":final, "key":"paused-for-this-drawing"}
        w.studio.last_asked=blocked
        w.studio.last_left=blocked["left"]
        if recoverable:
            pause_keep.save(blocked["key"],"phases","検品で保留",
                            state={"st":{"image":marked},"asked":blocked})
            if recoverable == "missing-pickle":
                (pause_keep.root() / f"{blocked['key']}.pickle").unlink()
        # Deliberately newer unrelated record: the Resume UI must stay bound to this drawing.
        pause_keep.save("other","phases","別作品",state={"st":{"image":helpers.colored(6)}})
        painted=self.h.flat().tobytes()
        layers=[(x.name, x.opacity,x.visible) for x in w.canvas.layers]
        said=len(self.h.said)
        w.thread=None
        with mock.patch.object(w,"offer_phase_ways",wraps=w.offer_phase_ways) as menu, \
                mock.patch.object(w,"pick_phase_way") as automatic, \
                mock.patch.object(w,"resume_paused",return_value=True) as resume, \
                mock.patch.object(w.activity,"offer_resume",wraps=w.activity.offer_resume) as affordance:
            w._finish()
            self.h.qapp.processEvents()
            self.assertEqual(menu.call_count+automatic.call_count,0,
                             "automatic QC hold must not open a fix menu, skip inspection, or restart")
            resume.assert_not_called()
            if recoverable is True:
                self.assertGreater(affordance.call_count,0)
                action=affordance.call_args.args[1]
                action()
                resume.assert_called_once_with(blocked["key"])
                self.assertEqual(pause_keep.state(blocked["key"])["st"]["image"].tobytes(),marked.tobytes())
            else:
                self.assertNotIn("作業を保留しました","".join(self.h.said[said:]))
        self.assertEqual(self.h.flat().tobytes(),painted)
        self.assertEqual([(x.name,x.opacity,x.visible) for x in w.canvas.layers],layers)
        notice="".join(self.h.said[said:])
        self.assertIn("指の線を確認できません",notice)
        self.assertNotIn("直し方:",notice)

    def test_old_ask_preference_does_not_open_menu(self): self.exercise("毎回聞く")
    def test_old_skip_preference_does_not_pass_failed_check(self): self.exercise("このまま進む")
    def test_old_restart_preference_does_not_redraw(self): self.exercise("構図から描き直す")
    def test_terminal_failure_defers_without_switching_to_old_resume(self): self.exercise("このまま進む",final=True)
    def test_absent_record_does_not_claim_recovery(self): self.exercise("毎回聞く",recoverable=False)
    def test_metadata_without_canvas_state_does_not_claim_recovery(self): self.exercise("毎回聞く",recoverable="missing-pickle")
