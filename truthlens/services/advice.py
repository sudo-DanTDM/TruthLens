"""Recommended next steps for each result."""

MEDIA = {
    "manipulated": ["Do not share this file as real.",
                    "Run a reverse image search (Google Lens, TinEye) to look for an earlier, unedited version.",
                    "Check whether the person shown, or a news outlet, has commented on it.",
                    "If it harms someone, report it to the platform. In India, use cybercrime.gov.in or call 1930."],
    "suspicious": ["Hold off on sharing until you know where the file came from.",
                   "Try a higher-quality copy. Compression and filters can raise the score.",
                   "Run a reverse image search for the original."],
    "authentic": ["Check the caption as well. Real pictures are often shared with a false story.",
                  "Find out who published it first and when.",
                  "Remember that new manipulation methods can go unnoticed."],
    "inconclusive": ["Try a larger or clearer copy, ideally with the face visible from the front.",
                     "Use a reverse image search, which does not depend on image quality."],
}
NEWS = {
    "manipulated": ["Do not share this story.", "Open the sources listed here and read what they found.",
                    "If a friend sent it, reply with the fact-check link."],
    "suspicious": ["Read the listed sources before you decide.", "Look for the same story on two established news sites.",
                   "Find the original study, statement or recording behind the claim."],
    "authentic": ["Open a listed source to confirm the details, such as dates and numbers.",
                  "Check that the headline matches the article."],
    "inconclusive": ["Search for the claim on a fact-checking site such as Snopes, Alt News or BOOM.",
                     "Shorten the claim to one plain sentence and run it again.",
                     "Treat the story as unconfirmed for now."],
}


def next_steps(kind, verdict):
    return (MEDIA if kind == "media" else NEWS).get(verdict, [])
