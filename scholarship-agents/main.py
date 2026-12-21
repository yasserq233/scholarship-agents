import argparse
import logging

import config


def pipeline() -> None:
    """Agent 1 finds scholarships, Agent 2 adds details, Agent 3 structures eligibility."""
    import details
    import discovery
    import eligibility

    log = logging.getLogger("pipeline")
    for name, fn in (("discovery", discovery.run_once), ("details", details.run_once),
                     ("eligibility", eligibility.run_once)):
        try:
            fn()
        except Exception:
            log.exception("%s agent failed; continuing", name)


def main() -> None:
    p = argparse.ArgumentParser(description="Scholarship agents")
    p.add_argument("mode", choices=["once", "discovery", "details", "eligibility", "schedule"],
                   help="once: discovery, details, then eligibility. schedule: same, now and every INTERVAL_HOURS")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.mode == "discovery":
        import discovery
        discovery.run_once()
    elif args.mode == "details":
        import details
        details.run_once()
    elif args.mode == "eligibility":
        import eligibility
        eligibility.run_once()
    elif args.mode == "once":
        pipeline()
    else:
        from datetime import datetime

        from apscheduler.schedulers.blocking import BlockingScheduler

        sched = BlockingScheduler()
        sched.add_job(pipeline, "interval", hours=config.INTERVAL_HOURS,
                      next_run_time=datetime.now(), max_instances=1, coalesce=True)
        logging.info("scheduler started: every %s hours", config.INTERVAL_HOURS)
        sched.start()


if __name__ == "__main__":
    main()
