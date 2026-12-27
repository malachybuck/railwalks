# railwalks

A free, non-commercial directory of UK walks you can reach by train. It links
out to the sites that publish the walks and does not copy their directions,
maps or GPS files.

The site is plain HTML, CSS and JavaScript (`index.html`, `style.css`, `app.js`)
reading `data/walks.json`. There is no build step.

## Fetching data

Open the **Actions** tab, choose **Get data**, press **Run workflow** and pick:

- **Station list**: builds `data/stations.csv` from the government's NaPTAN data
- **Walk list**: rebuilds `data/walks.json` from the Saturday Walkers Club list page

Walks whose stations can't be worked out go to `data/review.csv`. To settle one,
add its id and station codes (from `data/stations.csv`) to `data/overrides.csv`.

## Sources

- Stations: NaPTAN, Department for Transport
- Walks: [Saturday Walkers Club](https://www.walkingclub.org.uk/)
