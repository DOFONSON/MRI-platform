import base64
import binascii
from io import BytesIO
from typing import Annotated, Literal

from fastapi import HTTPException
from PIL import Image
from pydantic import BaseModel, Field, StringConstraints, model_validator

from .access import missing
from .db import timestamp
from .records import processing_data, read_processing, read_study, read_test_result, test_result_data

MAX_REPORT_BODY = 8 * 1024**2
MAX_IMAGES = 12
MAX_IMAGE_TEXT = 500_000
JPEG = "data:image/jpeg;base64,"
Interpretation = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]

TEST_LABELS = {"reaction": "Простая реакция", "flanker": "Задание Фланкера", "stroop": "Цвет и слово"}


class SliceImage(BaseModel):
    data: str = Field(max_length=MAX_IMAGE_TEXT)
    caption: str = Field(min_length=1, max_length=400)
    result_id: str | None = None
    filename: str | None = Field(default=None, max_length=255)


class MRISection(BaseModel):
    kind: Literal["mri"]
    study_id: str
    result_ids: list[str] = Field(default_factory=list, max_length=100)
    interpretation: str = Field(default="", max_length=5000)
    result_interpretations: dict[str, Interpretation] | None = Field(default=None, max_length=100)
    images: list[SliceImage] = Field(default_factory=list, max_length=MAX_IMAGES)


class TestSection(BaseModel):
    kind: Literal["test"]
    test_id: str
    interpretation: Interpretation


class ReportDocument(BaseModel):
    introduction: str = Field(default="", max_length=12000)
    conclusion: str = Field(default="", max_length=12000)
    sections: list[Annotated[MRISection | TestSection, Field(discriminator="kind")]] = Field(default_factory=list, max_length=60)

    @model_validator(mode="after")
    def unique_sections(self):
        studies = [section for section in self.sections if isinstance(section, MRISection)]
        tests = [section.test_id for section in self.sections if isinstance(section, TestSection)]
        if (len({section.study_id for section in studies}) != len(studies) or len(set(tests)) != len(tests)
                or sum(len(section.result_ids) for section in studies) > 100):
            raise ValueError("Проверьте список прикреплённых результатов")
        if sum(len(section.images) for section in studies) > MAX_IMAGES:
            raise ValueError(f"В отчёт можно добавить до {MAX_IMAGES} снимков")
        return self


def image_data(image):
    try:
        if not image.data.startswith(JPEG):
            raise ValueError
        raw = base64.b64decode(image.data[len(JPEG):], validate=True)
        with Image.open(BytesIO(raw), formats=["JPEG"]) as bitmap:
            if not (1 <= bitmap.width <= 1600 and 1 <= bitmap.height <= 1600):
                raise ValueError
            clean = BytesIO()
            bitmap.convert("RGB").save(clean, "JPEG", quality=86, optimize=True)
    except (ValueError, binascii.Error, OSError, Image.DecompressionBombError):
        raise HTTPException(422, "Не удалось прочитать снимок среза в формате JPEG") from None
    encoded = JPEG + base64.b64encode(clean.getvalue()).decode("ascii")
    if len(encoded) > MAX_IMAGE_TEXT:
        raise HTTPException(422, "Снимок среза слишком большой")
    return encoded


def resolve_mri(db, user, grant, section):
    results = [read_processing(db, user, result_id) for result_id in dict.fromkeys(section.result_ids)]
    if any(study.id != section.study_id or study.client_id != grant.client_id for _, _, _, study in results):
        raise missing()
    original = None
    if not results or any(image.result_id is None for image in section.images):
        original, _ = read_study(db, user, section.study_id)
        if original.client_id != grant.client_id:
            raise missing()
    study = original if original is not None else results[0][3]
    writable_files = {result.id: result.files for result, _, _, _ in results}
    for image in section.images:
        if image.result_id is None:
            if image.filename is not None:
                raise missing()
        elif not image.filename or not image.filename.lower().endswith((".nii", ".nii.gz")) or (
            image.filename not in writable_files.get(image.result_id, {})
        ):
            raise missing()
    return study, results


def resolve_test(db, user, grant, section):
    result, test, source = read_test_result(db, user, section.test_id)
    if source.client_id != grant.client_id:
        raise missing()
    return result, test


def validate_mri_interpretations(section):
    if set(section.result_interpretations or {}) != set(section.result_ids):
        raise HTTPException(422, "Заполните интерпретацию для каждого выбранного результата обработки МРТ")
    if not section.result_ids and not section.interpretation.strip():
        raise HTTPException(422, "Заполните интерпретацию исходного МРТ")


def build_document(db, user, grant, document):
    sections, processing, tests = [], [], []
    for section in document.sections:
        entry = section.model_dump()
        if isinstance(section, MRISection):
            validate_mri_interpretations(section)
            study, results = resolve_mri(db, user, grant, section)
            entry.update(title=study.name, created_at=timestamp(study.created_at), demo=bool(study.info.get("demo")),
                         interpretation=section.interpretation.strip(),
                         mri_results=[processing_data(*row) for row in results],
                         result_ids=[row[0].id for row in results])
            for image, snapshot in zip(section.images, entry["images"]):
                snapshot["data"] = image_data(image)
            processing.extend(entry["result_ids"])
        else:
            result, test = resolve_test(db, user, grant, section)
            entry.update(title=TEST_LABELS[test.code], created_at=timestamp(result.completed_at),
                         test_result=test_result_data(result, test))
            tests.append(result.id)
        sections.append(entry)
    return {
        "introduction": document.introduction.strip(), "sections": sections, "conclusion": document.conclusion.strip(),
        "demo": any(section.get("demo") for section in sections),
    }, processing, tests


def validate_document_access(db, user, grant, document):
    for section in ReportDocument.model_validate(document).sections:
        if isinstance(section, MRISection):
            validate_mri_interpretations(section)
            resolve_mri(db, user, grant, section)
        else:
            resolve_test(db, user, grant, section)
