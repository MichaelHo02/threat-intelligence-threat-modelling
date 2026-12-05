def direct_prompt(prose, schema):
    return ("Extract explicit architecture triplets using the schema. Return a JSON object "
            "with a triplets array. Each item has subject, relation and object strings and "
            "a mentions array. For each supporting passage, include one mention with "
            "anchor_text (the exact substring), char_start (zero-based inclusive integer) "
            "and char_end (exclusive integer). Count Unicode code points from the first "
            "character of the text after the [Text] header. Use multiple mentions when "
            "support spans separate sentences.\n[Schema Relations]\n" + schema + "\n[Text]\n" + prose)
