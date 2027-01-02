# Public snapshot of discussions 227–244 on 2027-01-01.
# Pairs are exact before / after values. Strings are independent facts.
timings = {
    "Jobs grouping": [842.54, 9.95], "Mock dispatch": [131.19, 3.04],
    "Daily analytics": [118.69, 4.15], "Opens report": [27.81, 2.96],
    "Query planning": [68.39, 26.07], "Filtering": [329.01, 226.64],
}
local = {"Valid JSON decoding": "98.8%", "Local edits": "93.4%"}
studies = [
    ("Dependency reduction", "Draft · Round 3", "imports", {"Wildcard imports":[100,59]}, "Staged candidate compared with the original codebase. Five cyclic groups remain.", [219]),
    ("Frontend responsiveness", "Merged · Round 1", "ms", {"Jobs grouping":timings["Jobs grouping"]}, "10,000 jobs. This measures one calculation within the page.", [116]),
    ("SQLite and reporting", "Merged · Round 1", "ms", {k:timings[k] for k in ["Daily analytics","Opens report"]}, "Analytics used 50,000 rows and 50 timestamps. The opens report used 10,000 jobs.", []),
    ("Search and dispatch", "Merged · Round 1", "ms", {k:timings[k] for k in ["Mock dispatch","Query planning","Filtering"]}, "1,000 mocked boards, 180 titles and 10,000 postings respectively. Network time excluded.", []),
    ("Parsing and ranking", "Merged + draft", "", {**local,"Neutral ranking time saved":"94.5%"}, "Local time reductions. Some ranking changes were staged. Cloud inference was outside the test.", [215]),
    ("Cold startup", "Draft · Round 3", "s", {"Jobs API":[11.96,9.19],"First visible row":[14.22,11.71]}, "Separate baseline at 758b65d. Round 2 API time increased from 12.802 to 13.138 s. More cold samples needed.", [215,218]),
    ("Dependency graph", "Draft · Round 3", "groups", {"Cyclic components":[6,5]}, "The static overlay produced matching results in two runs.", [219]),
    ("Concurrent writes", "Merged + draft", "files", {"Broken files":[7,0]}, "Observed over 1,200 races. Cross-process writes remain an open question.", []),
    ("CI runner usage", "Merged", "min", {"Full CI":[60,47],"Previously tested beta sync":[60,18]}, "Total runner minutes across jobs. Elapsed time differs.", []),
    ("Company discovery", "Validation pending", "", {"Default searches":"2 per day","Batch cap":"1,000","Sustained growth":"Unmeasured"}, "These are configuration values. Growth requires repeated observations.", []),
    ("Job pipeline audit", "Merged", "", {"Verified offline":"30 of 31","Partly implemented":"1","Live recall":"Unmeasured"}, "The audit tracks implementation coverage. Live precision is also unknown.", [118]),
    ("Catalog quality", "Released", "entries", {"Not-found labels":[26,16],"Invalid URL cells":[5,0]}, "974 rows retained. The final check read 15 pages or boards.", []),
    ("Resume tailoring", "Released + merged", "", {"Providers":"4",**local}, "Percentages show local time saved. Provider response time was outside the test.", []),
    ("Recruiter outreach", "Released", "", {"Background lookup":"1 per employer","Before sending":"Human review","Credit controls":"Budget aware"}, "Cost savings and reply rates remain unmeasured.", []),
    ("Privacy and uploads", "Released", "", {"Usage analytics":"Local only","Resume limit":"4.5 MB","Local tests passed":"444"}, "Test count reported in PR #92. No independent certification is implied.", [92]),
    ("Desktop channel isolation", "Beta", "", {"Extension permissions":"2","Rule tests":"19","Browser tests":"9"}, "Separate application identities and data. Beta installers are for testing.", []),
    ("Scheduling history", "Released", "s", {"Slow-site timeout":[25,10]}, "Configured timeout in v1.8.1. Total scan duration varies.", []),
    ("Time saved by operation", "Merged · Round 1", "ms", timings, "Independent local synthetic workloads. Each bar compares one operation with its own baseline.", []),
]
