"""What happens to the raw answers of the detection model. The model itself is not needed here."""

from drone_agent.detector import describe, without_doubles
from drone_agent.models import Detection


def seen(type: str, sureness: float, *box: float) -> Detection:
    kind = "person" if type == "person" else "vehicle"
    return Detection(kind, type, type, confidence=sureness, box=box)


def test_one_thing_with_two_names_is_counted_once():
    found = [seen("van", 0.6, 0.1, 0.1, 0.3, 0.2), seen("car", 0.8, 0.1, 0.1, 0.31, 0.21)]
    assert [it.type for it in without_doubles(found)] == ["car"]


def test_cars_side_by_side_are_two_cars():
    found = [seen("car", 0.8, 0.1, 0.1, 0.3, 0.2), seen("car", 0.7, 0.1, 0.19, 0.3, 0.3)]
    assert len(without_doubles(found)) == 2


def test_a_person_in_front_of_a_car_is_not_lost():
    found = [seen("car", 0.9, 0.1, 0.1, 0.5, 0.5), seen("person", 0.5, 0.2, 0.2, 0.22, 0.24)]
    assert len(without_doubles(found)) == 2


def test_the_count_is_a_plain_sentence():
    cars = [seen("car", 0.9, 0, 0, 0.1, 0.1)] * 3
    assert describe([*cars, seen("person", 0.5, 0, 0, 1, 1)]) == "3 cars and 1 person"
    assert describe([]) == "Nobody around"
