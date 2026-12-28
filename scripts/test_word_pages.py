"""Page-evidence tests with synthetic OOXML only. No Word or template files."""
from io import BytesIO
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from word_pages import read_pages, w


def xml(tag, content):
    return f'<w:{tag} xmlns:w="{w[1:-1]}">{content}</w:{tag}>'.encode()


def parts(*, direct='', before='120', body='示例注记', page=1):
    style = xml('styles', f"""
        <w:style w:styleId="Heading1"><w:name w:val="heading 1"/></w:style>
        <w:style w:styleId="Base"><w:name w:val="base"/>
          <w:pPr><w:spacing w:before="{before}" w:after="60"/></w:pPr></w:style>
        <w:style w:styleId="TableNote"><w:name w:val="table note"/>
          <w:basedOn w:val="Base"/><w:pPr><w:spacing w:after="80"/></w:pPr></w:style>
    """)
    document = xml('document', f"""
        <w:body>
          <w:p><w:hyperlink w:anchor="chapter">
            <w:r><w:t>标题</w:t><w:tab/><w:instrText>PAGEREF chapter</w:instrText>
              <w:t>{page}</w:t></w:r></w:hyperlink></w:p>
          <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
            <w:bookmarkStart w:name="chapter"/><w:r><w:t>标题</w:t></w:r></w:p>
          <w:p><w:pPr><w:pStyle w:val="TableNote"/>{direct}</w:pPr>
            <w:r><w:lastRenderedPageBreak/><w:t>{body}</w:t></w:r></w:p>
        </w:body>
    """)
    return {'word/styles.xml': style, 'word/document.xml': document,
            'word/endnotes.xml': xml('endnotes', '')}


class PageEvidenceTest(unittest.TestCase):
    def compare(self, **saved):
        original = parts(direct='<w:spacing w:before="120"/>')
        stream = BytesIO()
        with ZipFile(stream, 'w') as package:
            for name, payload in parts(**saved).items():
                package.writestr(name, payload)
        return read_pages(stream, ET.fromstring(original['word/document.xml']),
                          original, {'chapter': '标题'})

    def test_redundant_spacing_removed_on_save(self):
        for direct in ('', '<w:spacing w:after="80"/>'):
            self.assertEqual(self.compare(direct=direct),
                             {'chapter': {'page': 1, 'source': 'PAGEREF'}})

    def test_page_evidence_must_still_match(self):
        for change in ({'before': '100'}, {'body': '另一条注记'}, {'page': 2},
                       {'direct': '<w:spacing w:before="0"/>'},
                       {'direct': '<w:spacing w:after="60"/>'},
                       {'direct': '<w:spacing w:lineRule="exact"/>'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.compare(**change)


if __name__ == '__main__':
    unittest.main()
