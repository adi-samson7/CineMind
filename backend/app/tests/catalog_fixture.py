"""TEST DATA ONLY: an invented catalogue with clearly separated taste clusters.

None of these titles, people or ratings are real; the application never loads
this module.
"""

from __future__ import annotations

from datetime import date

from app.providers.metadata_normalizer import (
    NormalizedCredit,
    NormalizedEpisode,
    NormalizedSeason,
    NormalizedTitle,
)

# name, type, genres, keywords, overview, director, cast, lang, country, year, runtime,
# rating, votes, popularity
ROWS = [
    # philosophical science fiction
    ("Signal of Thought", "movie", ["Science Fiction", "Drama"], ["artificial intelligence", "consciousness", "existentialism"], "A scientist questions the meaning of consciousness when a machine asks about its own mortality.", "Ada Verne", ["Mira Holt", "Jon Pell"], "en", "US", 2018, 118, 7.9, 5000, 40),
    ("The Quiet Equation", "movie", ["Science Fiction", "Drama"], ["philosophy", "free will", "consciousness"], "A mathematician confronts free will and the meaning of humanity after decoding a message.", "Ada Verne", ["Jon Pell", "Sara Quinn"], "en", "GB", 2020, 126, 7.6, 1500, 18),
    ("Mortal Archive", "movie", ["Science Fiction", "Mystery"], ["identity", "artificial intelligence", "philosophy"], "An archivist of digital minds faces existential questions about identity and memory.", "Lio Brandt", ["Mira Holt"], "en", "DE", 2021, 109, 7.4, 900, 9),
    ("Echoes of Being", "movie", ["Science Fiction"], ["consciousness", "mortality"], "Two researchers debate whether an uploaded consciousness can still be called human.", "Lio Brandt", ["Sara Quinn"], "en", "US", 2016, 101, 7.1, 700, 7),
    # action science fiction
    ("Star Breaker", "movie", ["Science Fiction", "Action", "Adventure"], ["space battle", "alien invasion", "superhero"], "A pilot leads an epic space battle against an alien invasion with explosive chases.", "Rex Dalton", ["Cal Stone", "Nia Fox"], "en", "US", 2019, 142, 6.8, 20000, 190),
    ("Titan Strike", "movie", ["Science Fiction", "Action"], ["giant monster", "disaster", "blockbuster"], "Giant machines fight monsters in a spectacular action blockbuster full of explosive battles.", "Rex Dalton", ["Cal Stone"], "en", "US", 2021, 134, 6.4, 18000, 170),
    ("Nova Assault", "movie", ["Science Fiction", "Action", "Adventure"], ["alien invasion", "mercenary", "space battle"], "Mercenaries race against time in a high-octane alien invasion.", "Mo Keller", ["Nia Fox"], "en", "US", 2017, 128, 6.2, 9000, 120),
    ("Orbital Fury", "movie", ["Science Fiction", "Action"], ["heist", "space battle"], "A heist in orbit turns into an action-packed space battle.", "Mo Keller", ["Cal Stone"], "en", "US", 2022, 119, 6.1, 4000, 90),
    # emotional science fiction
    ("Letters Across Light", "movie", ["Science Fiction", "Drama"], ["father daughter relationship", "grief", "time travel"], "A father crosses time to reconcile with his daughter in a heartbreaking story of love and sacrifice.", "Hana Mori", ["Eli Ward", "Rin Sato"], "en", "US", 2015, 150, 8.2, 12000, 95),
    ("The Last Lullaby Station", "movie", ["Science Fiction", "Drama", "Family"], ["family", "sacrifice", "friendship"], "On a failing station, a mother's sacrifice binds a family in a moving tale of loss.", "Hana Mori", ["Rin Sato"], "ja", "JP", 2019, 112, 7.8, 2500, 22),
    # puzzle / nonlinear thrillers
    ("Fourth Recursion", "movie", ["Thriller", "Mystery", "Science Fiction"], ["time loop", "mind-bending", "multiple timelines"], "Caught in a time loop, a woman untangles multiple timelines before a shocking twist.", "Kai Aster", ["Lena Cross"], "en", "US", 2014, 104, 7.7, 8000, 60),
    ("Paper Memory", "movie", ["Thriller", "Mystery"], ["memory loss", "twist ending", "psychological thriller"], "A man with memory loss pieces together a conspiracy with an unexpected twist.", "Kai Aster", ["Lena Cross", "Omar Dee"], "en", "US", 2010, 113, 8.0, 15000, 80),
    ("Glass Hour", "movie", ["Thriller", "Drama"], ["psychological thriller", "obsession", "paranoia"], "An insomniac's obsession and paranoia blur what is real in a slow-burn descent.", "Vera Lund", ["Omar Dee"], "sv", "SE", 2013, 121, 7.3, 1200, 11),
    ("The Hollow Witness", "movie", ["Thriller", "Mystery", "Crime"], ["psychological thriller", "manipulation", "serial killer"], "A witness manipulates detectives in a dark psychological game of deception.", "Vera Lund", ["Lena Cross"], "en", "GB", 2017, 108, 7.0, 2200, 25),
    # Korean crime
    ("Cold Harbor Debt", "movie", ["Crime", "Thriller"], ["revenge", "gritty", "murder"], "A grieving cop crosses moral lines in a brutal revenge hunt through the harbor underworld.", "Park Do-yun", ["Han Ji-woo"], "ko", "KR", 2016, 124, 8.1, 3000, 30),
    ("Night Ledger", "movie", ["Crime", "Thriller", "Drama"], ["corruption", "anti-hero", "neo-noir"], "A corrupt accountant becomes an anti-hero amid betrayal in a dark neo-noir.", "Park Do-yun", ["Han Ji-woo", "Choi Min"], "ko", "KR", 2019, 131, 7.9, 2600, 28),
    ("The Eighth Alley", "movie", ["Crime", "Mystery"], ["detective", "cold case", "investigation"], "A detective reopens a cold case and finds corruption behind a disappearance.", "Seo Hae", ["Choi Min"], "ko", "KR", 2021, 116, 7.5, 800, 8),
    # romance and comedy
    ("Sunday at Marigold", "movie", ["Romance", "Comedy"], ["romantic comedy", "wedding", "feel-good"], "Two florists fall in love while planning a chaotic wedding in this feel-good romantic comedy.", "Tess Bloom", ["Ivy Lane", "Max Reed"], "en", "US", 2018, 98, 6.5, 3000, 55),
    ("Second Date Diaries", "movie", ["Romance", "Comedy"], ["romantic comedy", "love triangle"], "A hilarious love triangle unfolds over a summer of disastrous dates.", "Tess Bloom", ["Ivy Lane"], "en", "US", 2020, 94, 6.0, 1800, 45),
    ("Monsoon Promise", "movie", ["Romance", "Drama"], ["love story", "family", "wedding"], "Childhood friends fall in love against family wishes during the monsoon.", "Anil Rao", ["Priya Nair", "Dev Kumar"], "hi", "IN", 2015, 156, 7.2, 4000, 50),
    ("Laugh Track Lane", "movie", ["Comedy", "Family"], ["slapstick", "misadventure"], "A family's hilarious road trip becomes one misadventure after another.", "Gil Park", ["Max Reed"], "en", "CA", 2016, 91, 5.9, 900, 20),
    # horror
    ("The Cellar Choir", "movie", ["Horror", "Mystery"], ["gothic", "haunting", "remote village"], "An eerie remote village hides a haunting choir beneath its chapel.", "Noor Vale", ["Sara Quinn"], "en", "IE", 2019, 99, 6.7, 1100, 33),
    ("Skinless Night", "movie", ["Horror"], ["gore", "serial killer", "disturbing"], "A disturbing night of brutal violence traps strangers in a farmhouse.", "Noor Vale", ["Eli Ward"], "en", "US", 2012, 88, 5.4, 2400, 38),
    # grounded drama / history
    ("The Mill Strike", "movie", ["Drama", "History"], ["based on a true story", "labour rights"], "Based on a true story of workers who struggle for dignity in a mill town.", "Ruth Amari", ["Jon Pell"], "en", "GB", 2008, 117, 7.4, 1300, 12),
    ("River Teacher", "movie", ["Drama"], ["biography", "character study"], "A portrait of a rural teacher's everyday life and quiet inner struggle, slowly told.", "Anil Rao", ["Priya Nair"], "ml", "IN", 2022, 129, 8.3, 600, 6),
    # fantasy worlds
    ("Crown of Salt", "movie", ["Fantasy", "Adventure"], ["kingdom", "mythology", "epic battle"], "Rival kingdoms clash over an ancient magic system in a sprawling saga.", "Idris Fenn", ["Nia Fox"], "en", "NZ", 2013, 165, 7.5, 9000, 70),
    ("The Glass Empire", "movie", ["Fantasy", "Science Fiction"], ["empire", "fictional universe", "dystopia"], "A dystopian empire across many planets with intricate history and politics.", "Idris Fenn", ["Rin Sato"], "en", "US", 2023, 155, 7.3, 3500, 65),
    # series
    ("Nine Lanterns", "tv", ["Mystery", "Thriller", "Science Fiction"], ["time travel", "multiple timelines", "disappearance"], "A child's disappearance connects families across decades in interwoven timelines.", "Jonas Reiter", ["Lena Cross", "Omar Dee"], "de", "DE", 2017, 55, 8.7, 7000, 75),
    ("Saltmarsh Files", "tv", ["Crime", "Mystery", "Drama"], ["detective", "small town", "investigation"], "A detective investigates a murder that unsettles an isolated coastal town.", "Mara Quill", ["Sara Quinn"], "en", "GB", 2013, 50, 8.1, 3000, 40),
    ("The Informant's Wife", "tv", ["Crime", "Drama"], ["moral dilemma", "corruption", "double life"], "A woman leads a double life as moral compromise pulls her into the drug trade.", "Mara Quill", ["Priya Nair"], "en", "US", 2015, 48, 8.4, 6000, 85),
    ("Hearts on Floor Three", "tv", ["Comedy", "Romance"], ["sitcom", "romantic comedy"], "Neighbours fall in love and into hilarious trouble in a cheerful sitcom.", "Gil Park", ["Ivy Lane"], "en", "US", 2011, 24, 6.9, 2000, 60),
    ("Seoul Undertow", "tv", ["Crime", "Thriller"], ["revenge", "anti-hero", "conspiracy"], "A prosecutor turned anti-hero uncovers a conspiracy with shocking twists.", "Seo Hae", ["Han Ji-woo"], "ko", "KR", 2020, 62, 8.5, 1900, 35),
    ("Frontier Reach", "tv", ["Science Fiction", "Adventure"], ["galaxy", "space battle", "ensemble cast"], "A crew battles across the galaxy in an ensemble space adventure.", "Rex Dalton", ["Cal Stone", "Nia Fox"], "en", "US", 2016, 44, 7.0, 5000, 100),
    ("Mind Ward", "tv", ["Drama", "Mystery"], ["psychiatry", "trauma", "psychological"], "A psychiatrist's patients reveal trauma that threatens the doctor's own sanity.", "Vera Lund", ["Omar Dee"], "en", "US", 2019, 51, 7.8, 800, 10),
]
SEASONS = {  # series name -> (status, series type, episodes per season)
    "Nine Lanterns": ("Ended", "Scripted", [4, 4]),
    "Saltmarsh Files": ("Ended", "Miniseries", [4]),
    "The Informant's Wife": ("Ended", "Scripted", [3, 3, 3, 3]),
    "Hearts on Floor Three": ("Running", "Scripted", [4, 4, 4, 4, 4]),
    "Seoul Undertow": ("Ended", "Miniseries", [5]),
    "Frontier Reach": ("Running", "Scripted", [3, 3, 3]),
    "Mind Ward": ("Ended", "Scripted", [4, 4]),
}


def test_titles() -> list[NormalizedTitle]:
    titles = []
    for number, row in enumerate(ROWS, start=1):
        (name, media, genres, keywords, overview, director, cast, language, country, year,
         runtime, rating, votes, popularity) = row
        item = NormalizedTitle(
            media_type=media, provider="tmdb", external_id=str(1000 + number), title=name,
            overview=overview, original_language=language, release_date=date(year, 3, 1),
            runtime=runtime, popularity=float(popularity), popularity_source="tmdb",
            vote_average=rating, vote_count=votes, rating_source="tmdb", genres=genres,
            countries=[country], keywords=keywords, detail_level="full",
            crew=[NormalizedCredit(f"p-{director}", director,
                                   job="Director" if media == "movie" else "Creator")],
            cast=[NormalizedCredit(f"p-{p}", p, character="Lead", order=i)
                  for i, p in enumerate(cast)],
        )
        if media == "tv":
            status, kind, seasons = SEASONS[name]
            item.status, item.series_type = status, kind
            item.number_of_seasons = len(seasons)
            item.number_of_episodes = sum(seasons)
            item.episode_runtime = runtime
            item.seasons = [
                NormalizedSeason(
                    s, f"Season {s}", air_date=date(year + s - 1, 3, 1), episode_count=count,
                    episodes=[
                        NormalizedEpisode(s, e, f"Episode {e}", air_date=date(year + s - 1, 3, e),
                                          runtime=runtime)
                        for e in range(1, count + 1)
                    ],
                )
                for s, count in enumerate(seasons, start=1)
            ]
        titles.append(item)
    return titles
