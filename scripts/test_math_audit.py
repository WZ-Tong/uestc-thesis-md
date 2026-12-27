"""Regression tests for independent text extraction from the supported TeX subset."""
import unittest
from xml.etree import ElementTree as ET

from audit_word import norm_formula, plain
from word_parts import OmmlParser, M, W, MATH_SYMBOLS


def math_text(source):
    xml = OmmlParser(source).parse()
    node = ET.fromstring(f'<m:oMath xmlns:m="{M}" xmlns:w="{W}">{xml}</m:oMath>')
    return plain(''.join(t.text or '' for t in node.iter('{'+M+'}t')))


class FormulaAuditTests(unittest.TestCase):
    def agrees(self, source, expected):
        self.assertEqual(norm_formula(source), expected)
        self.assertEqual(math_text(source), expected)

    def test_literal_and_group_braces(self):
        source = r'S_{k}=\{x\in A:x\geq k\}'
        self.agrees(source, 'Sk={x∈A:x≥k}')
        self.assertEqual(norm_formula(source+r' \tag{1-2}'), 'Sk={x∈A:x≥k}')

    def test_every_supported_named_symbol(self):
        for name, symbol in MATH_SYMBOLS.items():
            with self.subTest(name=name):
                self.agrees('\\'+name, symbol)

    def test_relation_spacing_and_operands(self):
        self.agrees(r'p\ge q\,\land\,q\leq r', 'p≥q∧q≤r')
        self.agrees(r'i\geq t', 'i≥t')
        self.agrees(r'x_{a}-\mathrm{A-B}', 'xa−A-B')

    def test_escaped_text(self):
        self.agrees(r'\{\%\,\&\_\#\$\}', '{%&_#$}')
        self.agrees(r'\left\{n\in A\right\}', '{n∈A}')

    def test_structural_markup(self):
        self.agrees(r'\binom{n}{2}\cdot\frac{a}{b}', 'n2·ab')
        self.agrees(r'\begin{cases}1&x\ge 0\\0&x<0\end{cases}', '1x≥00x<0')

    def test_detect_symbol_loss_or_change(self):
        source = r'\{a\geq b\}'
        for damaged in ('a≥b', '{ab}', '{a≤b}', '{a≥b', 'a≥b}', '{b≥a}'):
            with self.subTest(damaged=damaged):
                self.assertNotEqual(norm_formula(source), damaged)

    def test_unknown_commands_cannot_disappear(self):
        with self.assertRaises(ValueError):
            norm_formula(r'p\unknown q')


if __name__ == '__main__':
    unittest.main()
