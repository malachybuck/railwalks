# railwalks

A free, non-commercial directory of UK walks you can reach by train. It links
out to the sites that publish the walks and does not copy their directions,
maps or GPS files.

The site is plain HTML, CSS and JavaScript (`index.html`, `style.css`, `app.js`)
reading `data/walks.json`. There is no build step.

## Fetching data

Train times refresh by themselves on the 3rd of each month. Re-reading the walk lists is
paused on that run until both sources have agreed to it (see `get-data.yml`). If a source is down or its
page has changed, its old data is kept and the run is marked as failed.

To refresh by hand, open the **Actions** tab, choose **Get data**, press **Run workflow** and pick:

- **Station list**: builds `data/stations.csv` from the government's NaPTAN data
- **Walk list**: rebuilds `data/walks.json` from the Saturday Walkers Club
  (day, short and city walks) and Slow Ways list pages
- **Train times**: works out Saturday, Sunday and weekday journey times and one-ticket walks from the
  national timetable. Run it when timetables change (usually May and December),
  and after **Walk list** if new walks have been added
- **Everything**: the full monthly refresh

Times from every station are in `data/from/`, one small file each, so the page only
loads the station someone picks.

Walks whose stations can't be worked out go to `data/review.csv`. To settle one,
add its id and station codes (from `data/stations.csv`) to `data/overrides.csv`.

## Sources

- Stations: NaPTAN, Department for Transport
- Train times: [Planar Network GB timetable](https://planarnetwork.github.io/gb-transit/) through [Transitous](https://transitous.org/sources/). Contains data derived from Rail Delivery Group under RSP Data Licence, DfT under OGL v3.0 and National Rail Enquiries under National Rail Enquiries Knowledgebase Licence
- Walks: [Saturday Walkers Club](https://www.walkingclub.org.uk/), and [Slow Ways](https://beta.slowways.org/) (© Slow Ways contributors) from a [collection by Hugh Hudson](https://beta.slowways.org/user/waylist/station-to-station-slowways/14706)
- TfL lines: Powered by TfL Open Data
- Counties: [postcodes.io](https://postcodes.io/)
