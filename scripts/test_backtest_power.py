import copy
import unittest

import backtest_power as bt
from test_replay_season import TEAMS, GAMES


class BacktestTests(unittest.TestCase):
    def test_no_same_day_or_future_leak(self):
        original,_=bt.observations(GAMES,TEAMS)
        changed=copy.deepcopy(GAMES)
        changed[2]["home_score"]=100
        altered,_=bt.observations(changed,TEAMS)
        self.assertEqual([r["x"] for r in original[:4]],[r["x"] for r in altered[:4]])
        self.assertNotEqual(original[-1]["x"],altered[-1]["x"])
        self.assertTrue(all(v==0 for v in original[0]["x"].values()))

    def test_delayed_results(self):
        data=copy.deepcopy(GAMES)
        data[0]["available_date"]="2026-04-04"
        a,_=bt.observations(data,TEAMS)
        data[0]["away_score"]=100
        b,_=bt.observations(data,TEAMS)
        self.assertEqual([r["x"] for r in a[:4]],[r["x"] for r in b[:4]])
        self.assertNotEqual(a[-1]["x"],b[-1]["x"])

    def test_fit_and_scoring(self):
        rows=[{"x":{"overall_current":x},"y":y} for x,y in [(-2,0),(-1,0),(1,1),(2,1)]]
        coeff=bt.fit(rows,"overall_current")
        self.assertGreater(coeff["slope"],0)
        self.assertGreater(bt.predict(rows[-1],"overall_current",coeff),.5)
        self.assertLess(bt.predict(rows[0],"overall_current",coeff),.5)
        self.assertAlmostEqual(bt.loss(.5,1),0.6931471805599453)

    def test_window_restored_and_weights(self):
        old=(bt.model.RECENT_FULL_WEIGHT_GAMES,bt.model.RECENT_MAX_GAMES)
        bt.observations(GAMES,TEAMS)
        self.assertEqual(old,(bt.model.RECENT_FULL_WEIGHT_GAMES,bt.model.RECENT_MAX_GAMES))
        for cfg in bt.CANDIDATES.values():
            if "weights" in cfg:
                self.assertAlmostEqual(sum(cfg["weights"]),1)

    def test_fixed_live_probability(self):
        row={"home_logit":0,"x":{"live_matchup_extended":100}}
        self.assertEqual(bt.predict(row,"live_matchup_extended",{"fixed":True,"slope":.25}),.8)


if __name__=="__main__":
    unittest.main()
