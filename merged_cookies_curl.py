import os
import argparse
import shutil
from datetime import datetime
from pymongo import MongoClient

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mongo-uri", default="mongodb://localhost:27017/")
    ap.add_argument("--mongo-db", default="cookies_db")
    ap.add_argument("--mongo-col", default="sessions")
    ap.add_argument("--drive", required=True, help="Local drive folder to save the curl txt file")
    args = ap.parse_args()

    client = MongoClient(args.mongo_uri)
    doc = client[args.mongo_db][args.mongo_col].find_one(
        sort=[("captured_at_utc", -1)]
    )
    if not doc or "cookie_header" not in doc:
        raise RuntimeError("No cookie_header found in Mongo")

    cookie_header = str(doc["cookie_header"]).replace("\n", "").replace("\r", "")

    # IMPORTANT: doubled braces {{ }} in JSON body so .format() doesn’t interpret them
    curl_template = """curl 'https://recruiter.foundit.sg/edge/recruiter/v4/recruiter-srp/api/v1/search-v1' \\
  -H 'accept: application/json, text/plain, */*' \\
  -H 'accept-language: en-US,en;q=0.9' \\
  -H 'content-type: application/json;charset=UTF-8' \\
  -H 'origin: https://recruiter.foundit.sg' \\
  -H 'referer: https://recruiter.foundit.sg/edge/recruiter/search-results-v1?cn=sea' \\
  -H 'user-agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36' \\
  -H 'x-channel-id: 4' \\
  -H 'x-sitecontext: monstersingapore' \\
  -H 'x-subchannel-id: 6' \\
  -b '{cookie}' \\
  --data-raw '{{"appName":"recSRP","reqParam":{{"corp_company_name":"Foundit (Formerly Monster)","subuid":868583,"session_scid":"6","revamp_search_enabled":false,"express_resumes":{{"size":2,"from":0}},"size":40,"recruiter_db_access_contexts":["monstersingapore"],"session_cid":"4","from":0,"sub_channel_id":6,"recruiter_company_name":"Foundit (Formerly Monster)","service_filter":{{"location":["China","Hong Kong","Indonesia","Macau","Malaysia","Philippines","Singapore","Taiwan","Thailand","Vietnam","China","Hong Kong","Indonesia","Macau","Malaysia","Philippines","Singapore","Taiwan","Thailand","Vietnam"]}},"channel_id":4,"corp_id":589965,"site_context":"monstersingapore","api_profile_flag":0,"filters":{{"company":{{"currency":"SGD","include_profiles_with_no_ctc":1,"include_profiles_with_no_notice_period":1,"immediate_joiner":0,"serving_notice_period":0,"any_scope":"c","designations_scope":"c","exclude_scope":"c"}},"education":{{"highest_second_cond":"AND","yop_from":0,"yop_to":0}},"location":{{"current_preferred_location_cond":"OR","preferred_locations_type":"same"}},"education_insight":{{"fast_phd":false,"from_prestigious_college":false,"recent_grad":false,"iim_grad":false,"iit_grad":false,"top100_asia_engineering_colleges":false,"top100_asia_mba_colleges":false,"top100_asia_colleges":false}},"personal_insight":{{"is_top_100_asia_college":false,"is_top_100_asia_eng_college":false,"is_top_100_asia_mba_college":false,"is_top_100_global_college":false,"is_top_100_global_eng_college":false,"is_top_100_global_mba_college":false,"is_top_100_india_college":false,"is_top_100_india_eng_college":false,"is_top_100_india_mba_college":false,"is_top_100_us_college":false,"is_top_100_us_eng_college":false,"is_top_100_us_mba_college":false,"is_top_500_asia_college":false,"is_top_500_asia_eng_college":false,"is_top_500_asia_mba_college":false,"is_top_500_global_college":false,"is_top_500_global_eng_college":false,"is_top_500_global_mba_college":false,"is_top_500_india_college":false,"is_top_500_india_eng_college":false,"is_top_500_india_mba_college":false,"is_top_500_us_college":false,"is_top_500_us_eng_college":false,"is_top_500_us_mba_college":false,"has_portfolio":false,"is_top10_thailand_mba_colleges":false,"is_top50_thailand_colleges":false,"is_top50_thailand_engineering_colleges":false,"is_top10_indonesia_mba_colleges":false,"is_top25_indonesia_engineering_colleges":false,"is_top50_indonesia_colleges":false,"is_top_50_china_colleges":false,"is_top_50_china_engineering":false,"is_top_50_china_mba_colleges":false,"is_top_25_vietnam_colleges":false,"is_top_25_vietnam_engineering":false,"is_top_25_hongkong_colleges":false,"is_top_50_hongkong_engineering_colleges":false,"is_top_10_hongkong_mba_colleges":false,"is_top_50_taiwan_colleges":false,"is_top_50_taiwan_engineering":false,"is_top_50_philippines_colleges":false,"is_top_50_philippines_engineering":false,"is_top_25_singapore_colleges":false,"is_top_25_singapore_engineering":false,"is_top_50_malaysia_colleges":false,"is_top_50_malaysia_engineering":false,"is_top_10_malaysia_mba":false,"is_top_50_uae_colleges":false,"is_top_50_uae_engineering":false,"is_top_50_saudi_arabia_colleges":false,"is_top_50_saudi_arabia_engineering":false,"is_top_25_egypt_colleges":false,"is_top_25_egypt_engineering":false,"is_top_10_qatar_colleges":false,"is_top_10_kuwait_mba_colleges":false,"is_top_10_kuwait_colleges":false,"is_top_10_kuwait_engineering_colleges":false,"is_top_10_qatar_mba_colleges":false,"is_top_10_qatar_engineering_colleges":false,"is_top_10_bahrain_colleges":false,"is_top_10_bahrain_engineering_colleges":false,"is_top_10_bahrain_mba_colleges":false,"is_top_15_oman_colleges":false,"is_top_10_oman_engineering_colleges":false,"is_top_10_oman_mba_colleges":false}},"experience_insight":{{"not_a_job_hopper":false,"startup_exp":false}},"work_experience_insights":{{"early_employee_of_startup":false,"founded_a_company":false,"seen_company_exit":false,"seen_company_ipo":false,"internally_promoted":false}},"show_only_contactable_profiles":false,"additional":{{"show_active_created":"active","active_created_days":180}}}},"strict":true,"refine_search":{{"sort_by":"relevance"}},"queries":{{"search_within":"contents","search_scope_id":1}},"is_page_one_req":true,"is_new_search_request":false,"is_corp_based_search":false}}'
"""

    curl_cmd = curl_template.format(cookie=cookie_header)

    ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    local_name = f"curl_with_cookie_{ts}.txt"

    # Write locally
    with open(local_name, "w", encoding="utf-8") as f:
        f.write(curl_cmd)
    print(f"[OK] Saved local file → {local_name}")

    # Copy to Drive folder
    os.makedirs(args.drive, exist_ok=True)
    drive_path = os.path.join(args.drive, local_name)
    shutil.copy(local_name, drive_path)
    print(f"[OK] Copied to Drive → {drive_path}")

if __name__ == "__main__":
    main()
