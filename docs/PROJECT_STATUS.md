# Document Analyzer project status

The source reviewed for this guide is [`dev-dharanish`](https://github.com/Dharanish99/Document_Analyzer/tree/dev-dharanish), revision `73c0a8a2b`. The branch contains the FastAPI backend. The default branch still hosts the earlier code snapshot.

| Stage | Current implementation |
| --- | --- |
| Upload | [FastAPI entry point](https://github.com/Dharanish99/Document_Analyzer/blob/73c0a8a2bb1a329cfdbb525fcee374475e52e4f2/app.py) assigns an ID, stores the file and schedules background work. |
| Image processing | [OpenCV preprocessing](https://github.com/Dharanish99/Document_Analyzer/blob/73c0a8a2bb1a329cfdbb525fcee374475e52e4f2/processor/preprocess.py) prepares images for [PaddleOCR](https://github.com/Dharanish99/Document_Analyzer/blob/73c0a8a2bb1a329cfdbb525fcee374475e52e4f2/ocr_engines/paddle_engine.py). |
| PDF text | [Text extraction](https://github.com/Dharanish99/Document_Analyzer/blob/73c0a8a2bb1a329cfdbb525fcee374475e52e4f2/processor/text_extract.py) reads the embedded text layer. Scanned-only PDFs need a separate fallback. |
| Classification | [Document router](https://github.com/Dharanish99/Document_Analyzer/blob/73c0a8a2bb1a329cfdbb525fcee374475e52e4f2/classifier/document_router.py) tries the trained model, similarity scoring and rules before returning `UNKNOWN`. |

## Verification and remaining work

The source and routes were inspected. A full OCR run has not been verified here. Test with synthetic examples, document which Python and model versions work together, and verify upload limits, data retention and access control before hosting it.

[Back to the project README](../README.md)
