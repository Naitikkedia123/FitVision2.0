import logging
from typing import Any

from ml.ml_predictor import MLDosagePredictor
from models.user_profile import UserProfile
from rules.dosage_validator import (
    ValidatedDosage,
    validate_predictions,
)

logger = logging.getLogger(__name__)


class Week1DosageService:
    def __init__(self, predictor=None):
        self.predictor = predictor if predictor is not None else MLDosagePredictor()

    def generate(
        self,
        user: UserProfile,
        exercises: list[dict[str, Any]],
    ) -> list[ValidatedDosage]:
        if not isinstance(user, UserProfile):
            raise TypeError("user must be a UserProfile.")

        if not isinstance(exercises, list):
            raise TypeError("exercises must be a list.")

        if not exercises:
            return []

        logger.debug("Starting Week-1 batch prediction for %d exercises", len(exercises))
        predictions = self.predictor.predict_batch(
            user=user,
            exercises=exercises,
        )
        return validate_predictions(predictions)
