# ocr_13: raw OCR text

Machine-read text (Chandra 2) of ***The Economist*** (London), read from the Internet Archive's scans of the weekly
issues (the Serials in Microfilm collection). *The Tropical Agriculturist* (Colombo, 1881–1945) cites it, and it was
read in the same run as [ocr_12](https://github.com/jburnford/ocr_12). Release 1.0.0 holds 501 issues and volume
indexes, 24,092 scan pages: one issue of 1 January 1870, and the run from January 1908 to April 1915. Its commercial
pages report markets and prices week by week, and its monthly trade supplements print tables of trade.

This is raw OCR, uncorrected, as the model produced it. It is a data repository: research projects cite and display
passages from these files. The landing page for all the OCR repositories is [jimclifford.ca/ocr](https://jimclifford.ca/ocr/).

**The collection grows.** More than 7,000 issues are queued for OCR. New issues are added in later releases; each
release's DOI fixes the set it holds (see *Releases*). A release only adds issues: files already published do not
change.

## Layout

| Path | What |
|---|---|
| `manifest/volumes.tsv` | One row per issue: id, archive.org identifier, title, volume, date, pages, OCR settings and date, licence, the scan it was read from (`source_url`), and the path of its text |
| `manifest/excluded.tsv` | Issues read but not published here, with the reason (none in this release) |
| `text/<decade>/<id>/<id>.md.gz` | The whole issue as one gzipped Markdown file. Tables are HTML `<table>` elements |
| `text/<decade>/<id>/<id>_metadata.json` | Chandra's page metadata (page size, token counts), `page_num` = scan page |
| `scripts/build_cited.py` | Builds this tree (and ocr_12 and ocr_14) from the OCR output |
| `scripts/fetch_ia_meta.py` | Fetches the archive.org item metadata for the scans |

`volume_id` is `<year>_<archive.org identifier>`, e.g. `1911_sim_economist_1911-06-10_72_3537`. Read a file with
`zcat`, or `gzip.open(path, "rt")` in Python.

**Page markers.** A line of the form `12------…` opens scan page 12 (pages count from 0, in the order of the scan;
page 0 has no marker). Running heads and page numbers are kept, so the printed page can be read from the page's first
line.

**Dates.** `date` is the issue date from archive.org. The 14 volume indexes carry the year (`date_note`: index to the
volume).

## Citing a passage

Cite the printed issue by date and page as usual, and point to the OCR text at a fixed commit, so that line numbers
never move:

    https://github.com/jburnford/ocr_13/blob/<commit>/text/<decade>/<id>/<id>.md.gz

with the scan page (from the page marker) and the line range in the unzipped file.

## OCR

Chandra 2 (`datalab-to/chandra-ocr-2`) served by vLLM, December 2026, on Alliance Canada GPU clusters:
`chandra --include-headers-footers --paginate_output --max-output-tokens 16000 --no-images --no-html`, vLLM
`--max-model-len 40000`. Every volume was checked before release: one page marker per scan page and no empty output.

Known limits of the model: rows of large tables (price lists, trade returns) can slip, so check figures against the
scan; images are not described; on blank or near-blank pages it sometimes writes invented text. Check a passage
against the scan (`source_url`) before you rely on it.

## Licence

All issues here were printed before 1926 and their scans carry no licence. The OCR text is dedicated to the public
domain under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). Issues printed after 1925 are not
published here unless their scan carries an open licence. Each issue's licence is in `manifest/volumes.tsv`, column
`licence`. If you hold rights in any work here, open an issue and it will be removed.

## Releases

- **1.0.0** (December 2026): 501 issues, 24,092 scan pages.
- **Unreleased** (the `main` branch): issues are added here as they are read, before the next release fixes them
  under a DOI. Now 2,218 issues and indexes, 74,477 scan pages: 1.0.0 plus 1,717 items
  read since (1843–1874).
  Cite a release, or this repository at the commit you used.

## Contact

Jim Clifford, HGIS Lab, University of Saskatchewan.
