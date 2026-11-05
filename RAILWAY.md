# Railway

Public URL: https://ugc-production-8bad.up.railway.app

Project: glorious-renewal  
Service: UGC  
Volume: ugc-volume mounted at `/data`  
Job files live on that volume at `/data/jobs`.

Videos your friend makes on Railway stay on that volume. They are not committed to GitHub.

To copy them into this repo's `jobs/` folder:

```bash
python3 pull_jobs.py
```

Or click **Pull videos from Railway** on the local home page.
