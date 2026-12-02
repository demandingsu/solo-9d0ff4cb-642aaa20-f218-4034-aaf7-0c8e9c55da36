"""样片定位测试：朴素逐一试配对拍、'?' 通配、改格影响、整块在布内、大布面。"""

import random
import time
import unittest

from app.fabric import MAX_SAMPLE_COLS, MAX_SAMPLE_ROWS, Fabric, FabricError


def brute_find(fabric, sample, col, start_row, limit):
    """朴素参照：逐纬试配，样片整块落在布内且可辨格全匹配才计为候选。"""
    sh, sw = len(sample), len(sample[0])
    last = fabric.height - sh
    total, rows = 0, []
    for r0 in range(start_row, last + 1):
        ok = True
        for i in range(sh):
            for j in range(sw):
                want = sample[i][j]
                if want != "?" and fabric.value_at(r0 + i, col + j) != want:
                    ok = False
                    break
            if not ok:
                break
        if ok:
            total += 1
            if len(rows) < limit:
                rows.append(r0)
    return total, rows


class SampleSearchTests(unittest.TestCase):
    def test_unknown_matches_anything_and_exact_sample(self):
        f = Fabric([[1, 0, 1, 0], [0, 1, 0, 1]], 5, 5, 2)  # 10 × 20
        sample = [[1, 0], [0, 1]]
        total, top = f.find_sample(sample, 0, 0, 20)
        self.assertEqual((total, top), brute_find(f, sample, 0, 0, 20))
        self.assertTrue(all(f.matches_sample_at(r, 0, sample) for r in top))
        # 全 '?' 样片：任何整块落在布内的起点都算候选
        blank = [["?"] * 2 for _ in range(2)]
        total, top = f.find_sample(blank, 3, 0, 20)
        self.assertEqual(total, (f.height - 2 + 1) * 1)  # 列固定，行数即候选数
        self.assertEqual(top, list(range(0, f.height - 2 + 1)))
        # 单个可辨格也能定位
        one = [["?"], ["?"]]
        one[1][0] = 1
        total, top = f.find_sample(one, 4, 0, 20)
        expect = [r for r in range(f.height - 1)
                  if f.value_at(r + 1, 4) == 1]
        self.assertEqual(total, len(expect))
        self.assertEqual(top[:3], expect[:3])

    def test_sample_must_fit_inside_fabric(self):
        f = Fabric([[1, 0]], 3, 3, 1)  # 6 × 6
        # 列号使最右经线超出布边 => 报错
        with self.assertRaises(FabricError):
            f.find_sample([[1, 0, 1]], 4, 0)
        # 列号 0 时 3 经放得下 => 正常返回
        total, _ = f.find_sample([[1, 0, 1]], 0, 0)
        self.assertIsInstance(total, int)
        # 起始纬号让样片底行越出布底 => 报错
        with self.assertRaises(FabricError):
            f.find_sample([[1], [0], [1]], 0, 4)
        # 样片本身超过 12 纬或 6 经 => 报错
        with self.assertRaises(FabricError):
            f.find_sample([[1] * MAX_SAMPLE_COLS + [1]], 0, 0)
        with self.assertRaises(FabricError):
            f.find_sample([[1] for _ in range(MAX_SAMPLE_ROWS + 1)], 0, 0)
        with self.assertRaises(FabricError):
            f.find_sample([["2"]], 0, 0)

    def test_edits_change_candidates_before_and_after(self):
        # 全 1 布面，样片 [1,1]（2 纬 × 1 经）本来处处成立
        f = Fabric([[1]], 10, 4, 2)
        sample = [[1], [1]]
        total, _ = f.find_sample(sample, 0, 0, 20)
        self.assertEqual(total, f.height - 1)
        # 把 (3,0) 翻成 0：起点 3 与 2 的样片失配，候选减少 2
        f.flip(3, 0)
        total_after, top = f.find_sample(sample, 0, 0, 20)
        self.assertEqual(total_after, f.height - 1 - 2)
        self.assertNotIn(3, top)
        self.assertNotIn(2, top)
        # 恢复后又回到原来的候选总数
        f.revert(3, 0)
        total_restored, _ = f.find_sample(sample, 0, 0, 20)
        self.assertEqual(total_restored, f.height - 1)

    def test_edit_outside_sample_column_range_does_not_affect(self):
        f = Fabric([[1]], 10, 10, 2)
        sample = [[1]]
        f.flip(4, 8)  # 不在样片所在列（列号 0）
        total, top = f.find_sample(sample, 0, 0, 20)
        self.assertEqual(total, f.height)
        # 查看该列时 (4,8) 已改
        total8, top8 = f.find_sample(sample, 8, 0, 20)
        self.assertEqual(total8, f.height - 1)
        self.assertNotIn(4, top8)

    def test_random_fuzz_against_brute_force(self):
        rng = random.Random(20261202)
        for trial in range(120):
            ph, pw = rng.randint(1, 4), rng.randint(1, 4)
            pattern = [[rng.randint(0, 1) for _ in range(pw)] for _ in range(ph)]
            f = Fabric(pattern, rng.randint(1, 7), rng.randint(1, 7),
                       rng.randint(1, 3))
            for _ in range(rng.randint(0, 5)):
                f.flip(rng.randrange(f.height), rng.randrange(f.width))
            sh = rng.randint(1, min(MAX_SAMPLE_ROWS, f.height))
            sw = rng.randint(1, min(MAX_SAMPLE_COLS, f.width))
            c0 = rng.randrange(0, f.width - sw + 1)
            r0 = rng.randrange(0, f.height - sh + 1)
            sample = [[f.value_at(r0 + i, c0 + j) for j in range(sw)]
                      for i in range(sh)]
            for i in range(sh):
                for j in range(sw):
                    if rng.random() < 0.35:
                        sample[i][j] = "?"
            # 打乱部分可辨格，制造“不匹配”，也覆盖无候选的情况
            if rng.random() < 0.5:
                i, j = rng.randrange(sh), rng.randrange(sw)
                sample[i][j] = rng.randint(0, 1)
            start = rng.randrange(0, f.height - sh + 1)
            limit = rng.randint(1, 25)
            got = f.find_sample(sample, c0, start, limit)
            self.assertEqual(
                got, brute_find(f, sample, c0, start, limit),
                f"trial {trial}: start={start} size={sh}x{sw}",
            )

    def test_large_height_uses_periodicity(self):
        # 100000 纬 × 多列：按纹样周期计数，不逐纬试配
        f = Fabric([[1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 0]],
                   25000, 2, 3)  # 100000 × 6
        sample = [[1, 0, 0], [0, 1, 0]]
        t0 = time.time()
        total, top = f.find_sample(sample, 0, 90000, 20)
        self.assertLess(time.time() - t0, 1.0)
        # 与逐纬朴素结果一致（只核对起始范围偏后的部分，朴素实现可承受）
        expect = brute_find(f, sample, 0, 90000, 20)
        self.assertEqual((total, top), expect)
        # 加稀疏改格后仍快速且一致
        rng = random.Random(5)
        for _ in range(40):
            f.flip(rng.randrange(f.height), rng.randrange(f.width))
        t0 = time.time()
        got = f.find_sample(sample, 0, 50000, 20)
        self.assertLess(time.time() - t0, 1.0)
        self.assertEqual(got, brute_find(f, sample, 0, 50000, 20))

    def test_verify_helpers(self):
        f = Fabric([[1, 0]], 3, 3, 1)  # 6 × 6
        sample = [["?"], [1]]
        self.assertTrue(f.sample_fits(0, 0, sample))
        self.assertFalse(f.sample_fits(5, 0, sample))
        self.assertTrue(f.matches_sample_at(0, 0, sample))   # (1,0) = 1
        self.assertFalse(f.matches_sample_at(0, 0, [["?"], [0]]))
        # 样片覆盖范围的实际值可供界面定位差异
        self.assertEqual(f.sample_col_values(0, 0, [[1, 0]]), [[1, 0]])


if __name__ == "__main__":
    unittest.main(verbosity=2)
