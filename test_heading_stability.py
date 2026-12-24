"""Regression: formatting separators must not monopolize the Python GIL."""
import time
import unittest
import studio_web as s
import autofilm as af

class HeadingStability(unittest.TestCase):
    def test_director_separators(self):
        for decoration in ('-', '#', '*', '>','- * # > 🎬 '):
            text=(decoration*2000)+'\n## **CLIP 30 [NEW]**\nA complete scene.\n'
            begin=time.monotonic()
            self.assertEqual(s.prompt_clip_number(text),30)
            self.assertEqual([s.clip_int(m[2]) for m in s.script_headings(text)],[30])
            self.assertLess(time.monotonic()-begin,1)
    def test_full_script_separator_fields(self):
        script='TITLE: Test\n'+'-'*2000+'\n'
        for i in range(1,101):
            script+=f'CLIP {i} [NEW]\n'+'*'*150+'\nDuration: 30 seconds\nGeneration Method: NEW\nScene dialogue and action.\n'+'-'*150+'\n'
        begin=time.monotonic()
        result=af.full_script_parts(script,30)
        self.assertEqual(len(result[1]),100)
        self.assertLess(time.monotonic()-begin,2)
if __name__=='__main__':unittest.main()
