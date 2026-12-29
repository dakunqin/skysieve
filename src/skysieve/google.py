from datetime import datetime
from urllib.parse import urlencode
from fast_flights import FlightQuery, Passengers, create_query
from .models import FlightSegment


def query(origin, destination, date, currency):
    return create_query(flights=[FlightQuery(date, origin, destination)],
                        passengers=Passengers(adults=1), currency=currency,
                        language="en", hide_separate_and_self_transfer=True)


def link(q):
    return "https://www.google.com/travel/flights?" + urlencode(q.params())


def local(value):
    return datetime(*value.date, *value.time)


def normalize(results, q, currency, source):
    segments = []
    for item in results:
        legs = item.flights
        if not legs or not item.price or item.price <= 0:
            continue
        duration = sum(s.duration for s in legs)
        for a, b in zip(legs, legs[1:]):
            duration += int((local(b.departure) - local(a.arrival)).total_seconds() // 60)
        segments.append(FlightSegment(
            source=source, airline=", ".join(item.airlines), flight_no="未知",
            origin=legs[0].from_airport.code, destination=legs[-1].to_airport.code,
            depart_time=local(legs[0].departure), arrive_time=local(legs[-1].arrival),
            duration_minutes=duration, stops=len(legs)-1,
            price=item.price, currency=currency, booking_url=link(q)))
    return segments
