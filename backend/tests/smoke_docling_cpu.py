"""Exercise the production upload-to-export path with public test fixtures."""

import argparse
import hashlib
import io
import json
import logging
import os
import tempfile
import time
import zipfile
from contextlib import closing
from pathlib import Path

import pypdfium2
from PIL import Image, ImageDraw, ImageFont

SCAN_TEXT = 'INSPECTION REPORT'
OCR_FILES = (
    'PP-OCRv6_det_small.pth',
    'ch_ppocr_mobile_v2.0_cls_mobile.pth',
    'PP-OCRv6_rec_small.pth',
    'ppocrv6_dict.txt',
)


def make_scan() -> bytes:
    scan = Image.new('RGB', (1000, 1250), 'white')
    ImageDraw.Draw(scan).text(
        (100, 300), SCAN_TEXT, font=ImageFont.load_default(size=54), fill='black',
    )
    with io.BytesIO() as buffer:
        scan.save(buffer, format='PDF', resolution=150)
        return buffer.getvalue()


def pdf_text(pdf: bytes) -> list[str]:
    with pypdfium2.PdfDocument(pdf) as document:
        texts = []
        for number in range(len(document)):
            with closing(document[number]) as page, closing(page.get_textpage()) as textpage:
                texts.append(textpage.get_text_range().strip())
        return texts


def convert(client, name: str, source: bytes, page_count: int, marker: str, *, expect_figures: bool) -> None:
    from app.artifacts import _local_image_links

    response = client.post('/api/jobs', files={'file': (name, source, 'application/pdf')})
    assert response.status_code == 202, response.text
    job_path = '/api/jobs/' + response.json()['id']
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        response = client.get(job_path)
        response.raise_for_status()
        job = response.json()
        if job['state'] in {'complete', 'failed', 'interrupted'}:
            break
        time.sleep(1)
    else:
        raise AssertionError(f'{name}: timed out waiting for conversion')
    assert job['state'] == 'complete', (name, job['state'], job.get('error'))
    assert job['source_page_count'] == len(job['pages']) == page_count
    assert all(page.strip() for page in job['pages']), name
    assert marker.casefold() in ' '.join(job['markdown'].casefold().split()), name

    response = client.get(job_path + '/download')
    response.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.testzip() is None
        manual = archive.read('manual.md')
        assert manual.decode() == job['markdown']
        manifest = json.loads(archive.read('metadata.json'))
        index = json.loads(archive.read('image-index.json'))['images']
        paths = _local_image_links(manual.decode())
        if expect_figures:
            assert paths, f'{name}: expected figure references'
        assert paths == {image['path'] for image in index}
        assert sorted(archive.namelist()) == sorted({'manual.md', 'metadata.json', 'image-index.json'} | paths)
        assert manifest['page_count'] == page_count
        assert manifest['image_count'] == len(paths)
        assert manifest['source_pdf_sha256'] == hashlib.sha256(source).hexdigest()
        assert manifest['artifact_checksums'] == {
            path: hashlib.sha256(archive.read(path)).hexdigest()
            for path in paths | {'manual.md', 'image-index.json'}
        }
        for item in index:
            path = item['path']
            assert item['sha256'] == manifest['artifact_checksums'][path]
            with Image.open(io.BytesIO(archive.read(path))) as picture:
                assert picture.format == 'PNG'
                picture.verify()
    print(f'{name}: {page_count} pages, {len(paths)} PNGs, ZIP verified')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('native_pdf', nargs='?', type=Path)
    inputs.add_argument('--write-scan', type=Path)
    args = parser.parse_args()
    scanned = make_scan()
    assert pdf_text(scanned) == [''], 'The generated scan must have no PDF text layer'
    if args.write_scan:
        with args.write_scan.open('xb') as output:
            output.write(scanned)
        return

    assert (os.getuid(), os.getgid()) == (10001, 10001)
    cache = Path(os.environ['PDF2MD_RAPIDOCR_MODEL_DIR'])
    assert cache == Path('/home/pdf2md/.cache/rapidocr')

    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.settings import Settings

    logging.basicConfig(level=logging.INFO)
    native = args.native_pdf.read_bytes()
    native_text = pdf_text(native)
    assert len(native_text) == 2 and all(native_text), 'Expected the two-page USGS text fixture'
    with tempfile.TemporaryDirectory(prefix='pdf2md-smoke-jobs-') as directory:
        with TestClient(create_app(Settings(root=Path(directory)))) as client:
            engines = client.get('/api/engines')
            engines.raise_for_status()
            assert any(
                engine['id'] == 'docling' and engine['available']
                for engine in engines.json()['engines']
            )
            convert(client, 'streamgage.pdf', native, 2, 'streamgage', expect_figures=True)
            convert(client, 'inspection-scan.pdf', scanned, 1, SCAN_TEXT, expect_figures=False)

    for name in OCR_FILES:
        artifact = cache / name
        assert artifact.is_file(), f'Missing OCR artifact: {name}'
        details = artifact.stat()
        assert details.st_size > 0 and details.st_uid == 10001, name
    print('All four RapidOCR artifacts are present in the mounted model cache.')


if __name__ == '__main__':
    main()
