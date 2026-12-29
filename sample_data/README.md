# Sample data

| File | What it is | Expected label |
|---|---|---|
| `ai_generated_face.jpg` | A person who does not exist, made by StyleGAN. Public domain, [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:This_Person_Does_Not_Exist_example.jpg) | Likely Manipulated / Misleading |
| `real_portrait.jpg` | Official astronaut portrait, NASA image jsc2026e035015 | Likely Authentic |
| `real_interview.mp4` | 15 seconds of a NASA interview from 4 October 2019 (iss061m2627771232), cut without re-encoding | Likely Authentic |
| `misleading_article.txt` | Written for this project. First line is the headline | Suspicious or Likely Manipulated / Misleading |
| `ordinary_article.txt` | Written for this project from public facts. First line is the headline | Depends on what the news search returns that day |

Claims to try on the Headline tab: "COVID-19 vaccines contain microchips", "5G towers are spreading the coronavirus",
"India lands spacecraft near the Moon's south pole".

NASA media is generally free to use. It does not imply that NASA endorses this project.
No face-swap sample is included, because that would mean publishing a manipulated picture of a real person.
Research sets such as FaceForensics++ provide them on request.
