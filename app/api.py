"""REST routes for users and profiles."""

from collections.abc import Iterator
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)
from sqlalchemy.orm import Session, sessionmaker

from app.cart import locked_user
from app.catalog import Allergen, Catalog, City
from app.db import User
from app.eta import distance_km
from app.policy import Diet, parse_allergens
from app.users import create_user, display_address, find_user

MAX_KM_FROM_CITY = 50


# --- Reading input ---


def _clean(value: Any) -> Any:
    return value.strip().lower() if isinstance(value, str) else value


def _clean_city(value: Any) -> Any:
    return value.strip().title() if isinstance(value, str) else value


def _read_allergens(value: Any) -> frozenset[Allergen]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError("must be a list of words, for example ['peanut'] or []")
    return parse_allergens(value)


def _not_bool(value: Any) -> Any:
    if isinstance(value, bool):  # Python would read true as 1 rupee
        # Pydantic turns a ValueError into a 422, but not a TypeError.
        raise ValueError("must be a whole number")  # noqa: TRY004
    return value


def _one_line(value: str) -> str:
    text = " ".join(value.split())
    if not text or not text.isprintable():
        raise ValueError("must be readable text")
    return text


DietIn = Annotated[Diet, BeforeValidator(_clean)]
CityIn = Annotated[City, BeforeValidator(_clean_city)]
AllergensIn = Annotated[frozenset[Allergen], BeforeValidator(_read_allergens)]
BudgetIn = Annotated[int, BeforeValidator(_not_bool), Field(ge=1, le=1_000_000)]
AddressIn = Annotated[str, Field(max_length=300), AfterValidator(_one_line)]


class EvalTokenRequest(BaseModel):
    """`allergens` is required, so a misspelt field name cannot silently drop an allergy."""

    diet: DietIn
    allergens: AllergensIn
    city: CityIn
    budget: BudgetIn | None = None


class EvalTokenResponse(BaseModel):
    token: str


class ProfilePatch(BaseModel):
    """Only the fields that are sent are changed. A null clears address, lat, lng or budget."""

    model_config = ConfigDict(extra="forbid")

    # A default is not validated, so None here means "not sent", while a sent null is an error.
    diet: DietIn = None
    allergens: AllergensIn = None
    city: CityIn = None
    budget: BudgetIn | None = None
    address: AddressIn | None = None
    lat: float | None = Field(None, ge=-90, le=90, allow_inf_nan=False)
    lng: float | None = Field(None, ge=-180, le=180, allow_inf_nan=False)

    @model_validator(mode="after")
    def _lat_and_lng_come_together(self) -> "ProfilePatch":
        sent = {"lat", "lng"} & self.model_fields_set
        if len(sent) == 1 or (self.lat is None) != (self.lng is None):
            raise ValueError("send lat and lng together, or both as null")
        return self


class Profile(BaseModel):
    user_id: str
    city: str
    address: str
    lat: float | None
    lng: float | None
    diet: str
    allergens: list[str]
    budget: int | None


def _to_profile(user: User) -> Profile:
    return Profile(
        user_id=user.id,
        city=user.city,
        address=display_address(user),
        lat=user.lat,
        lng=user.lng,
        diet=user.diet,
        allergens=user.allergens,
        budget=user.budget,
    )


async def _show_validation_error(
    _: Request, error: RequestValidationError
) -> JSONResponse:
    """FastAPI's usual 422 body without the echoed input, which may not be valid JSON (NaN)."""
    detail = [{key: e[key] for key in ("loc", "msg", "type")} for e in error.errors()]
    return JSONResponse({"detail": detail}, status_code=422)


# --- Routes ---


def make_login(sessions: sessionmaker[Session]) -> tuple[Any, Any]:
    """The two argument types routes use: a database session, and the user the bearer token belongs to."""
    bearer = (
        HTTPBearer()
    )  # answers 401 with `WWW-Authenticate: Bearer` if there is no token

    def open_session() -> Iterator[Session]:
        with sessions() as session:
            yield session

    DbSession = Annotated[Session, Depends(open_session)]

    def current_user(
        session: DbSession,
        credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer)],
    ) -> User:
        user = find_user(session, credentials.credentials)
        if user is None:
            raise bearer.make_not_authenticated_error()
        return user

    return DbSession, Annotated[User, Depends(current_user)]


def add_api(app: FastAPI, catalog: Catalog, DbSession: Any, CurrentUser: Any) -> None:
    app.add_exception_handler(RequestValidationError, _show_validation_error)

    @app.post("/api/eval/token")
    def create_eval_token(
        body: EvalTokenRequest, session: DbSession
    ) -> EvalTokenResponse:
        """Create a new user and return their token. Open to everyone, as the contest requires."""
        _, token = create_user(
            session,
            city=body.city,
            diet=body.diet,
            allergens=body.allergens,
            budget=body.budget,
        )
        return EvalTokenResponse(token=token)

    @app.get("/api/profile")
    def get_profile(user: CurrentUser) -> Profile:
        return _to_profile(user)

    @app.patch("/api/profile")
    def patch_profile(
        body: ProfilePatch, caller: CurrentUser, session: DbSession
    ) -> Profile:
        """The user's own edit. This is the only way a restriction can be loosened."""
        # Locked, so an edit is checked against the profile as it is when it is saved.
        with locked_user(session, caller.id) as user:
            changes = body.model_dump(exclude_unset=True)
            city = changes.get("city", user.city)
            if body.lat is not None:
                km = distance_km(body.lat, body.lng, *catalog.centroids[City(city)])
                if km > MAX_KM_FROM_CITY:
                    message = f"lat and lng are {km:.0f} km from the centre of {city}"
                    problem = {
                        "loc": ["body", "lat"],
                        "msg": message,
                        "type": "too_far",
                    }
                    raise HTTPException(422, detail=[problem])
            if city != user.city:
                # The old address is in the old city, so drop it unless a new one was sent.
                changes = {"address": None, "lat": None, "lng": None} | changes
            if "allergens" in changes:
                changes["allergens"] = sorted(changes["allergens"])

            for field, value in changes.items():
                setattr(user, field, value)
        return _to_profile(user)
