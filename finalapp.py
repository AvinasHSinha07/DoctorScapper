import sys
import threading
import json
import time
import random
import os
import re

import tkinter as tk
from tkinter import filedialog, scrolledtext, messagebox, BooleanVar
from tkinter import ttk

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException

from webdriver_manager.chrome import ChromeDriverManager
import undetected_chromedriver as uc

# ==============================================================================
#  SCRAPING LOGIC (MODIFIED TO SAVE NOT FOUND LISTS)
# ==============================================================================

def run_sharecare(input_file, output_folder, headless, log):
    log("Sharecare: Initializing Optimized Browser...")

    options = webdriver.ChromeOptions()
    prefs = {"profile.managed_default_content_settings.images": 2}
    options.add_experimental_option("prefs", prefs)
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)

    if headless:
        options.add_argument("--headless=new")
        options.add_argument("--window-size=1920,1080")
    else:
        options.add_argument("--start-maximized")

    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=options)

    def safe_click(driver, element):
        try:
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
            time.sleep(0.2)
            element.click()
        except Exception:
            driver.execute_script("arguments[0].click();", element)

    def extract_last_name(full_name: str) -> str:
        if not full_name:
            return ""
        name = full_name.strip()
        name = re.sub(r'^(Dr\.?|Doctor)\s+', '', name, flags=re.IGNORECASE)
        name = name.split(',')[0].strip()
        parts = name.split()
        if not parts:
            return ""
        return parts[-1].lower()

    def scrape_doctor(driver, doctor_name, city, state):
        data = {
            "doctor_name": doctor_name,
            "status": "Failed",
            "details": {}
        }

        try:
            driver.get("https://providers.sharecare.com/find-a-doctor")

            try:
                btn = WebDriverWait(driver, 1).until(
                    EC.element_to_be_clickable((By.ID, "onetrust-accept-btn-handler"))
                )
                btn.click()
            except:
                pass

            try:
                name_input = WebDriverWait(driver, 10).until(
                    EC.visibility_of_element_located((By.ID, "what"))
                )
                location_input = driver.find_element(By.ID, "where")

                name_input.clear()
                name_input.send_keys(doctor_name)

                location_input.clear()
                location_input.send_keys(f"{city}, {state}")
                time.sleep(1)
                location_input.send_keys(Keys.RETURN)

                WebDriverWait(driver, 10).until(
                    lambda d: d.find_elements(By.CSS_SELECTOR, ".ProviderCard, .ProviderCardAlternative") or
                              d.find_elements(By.CLASS_NAME, "ProviderResultsPage-title")
                )

            except TimeoutException:
                log("Sharecare: Search timed out.")
                data["status"] = "DOCTOR NOT FOUND"
                return data

            page_source = driver.page_source.lower()
            if "0 result" in page_source or "no results" in page_source or "didn’t find any results" in page_source:
                log("Sharecare: 0 results reported.")
                data["status"] = "DOCTOR NOT FOUND"
                return data

            target_last = extract_last_name(doctor_name)
            chosen_card = None
            try:
                cards = driver.find_elements(By.CSS_SELECTOR, ".ProviderCard, .ProviderCardAlternative")
                for card in cards:
                    try:
                        name_el = card.find_element(By.CSS_SELECTOR, ".ProviderCard-name, a")
                        prov_name = name_el.text.strip()
                        if extract_last_name(prov_name) == target_last:
                            chosen_card = card
                            break
                    except:
                        continue

                if not chosen_card:
                    log("Sharecare: No result cards with matching last name.")
                    data["status"] = "DOCTOR NOT FOUND"
                    return data

                try:
                    link = chosen_card.find_element(By.TAG_NAME, "a")
                    safe_click(driver, link)
                except:
                    safe_click(driver, chosen_card)

                WebDriverWait(driver, 8).until(
                    EC.presence_of_element_located(
                        (By.CLASS_NAME, "ProviderLeadStyleTwo-meta")
                    )
                )

            except Exception as e:
                log(f"Sharecare: Error clicking profile: {str(e)[:50]}")
                data["status"] = "DOCTOR NOT FOUND"
                return data

            profile_details = {}
            try:
                try:
                    rating_text = driver.find_element(
                        By.XPATH,
                        "//div[contains(@class, 'ProviderLeadStyleTwo-count')]"
                    ).get_attribute("textContent").strip().split()[0]
                    profile_rating = float(rating_text)
                except:
                    profile_rating = 0.0

                age_val = 0
                try:
                    meta = driver.find_element(
                        By.CLASS_NAME, "ProviderLeadStyleTwo-meta"
                    ).text.strip()
                    specialty = meta
                    if "Age" in meta:
                        parts = meta.split(' Age ')
                        specialty = parts[0].strip()
                        if len(parts) > 1:
                            digits = re.findall(r"\d+", parts[1])
                            age_val = int(digits[0]) if digits else 0
                except:
                    specialty = "Unknown"

                years_exp_val = 0
                try:
                    years_text = driver.find_element(
                        By.CLASS_NAME, "ProviderLeadStyleTwo-experience"
                    ).text.strip()
                    digits = re.findall(r"\d+", years_text)
                    years_exp_val = int(digits[0]) if digits else 0
                except:
                    pass

                profile_details = {
                    "rating": profile_rating,
                    "age": age_val,
                    "specialty": specialty,
                    "years_experience": years_exp_val
                }
            except Exception:
                pass

            conditions_list = []
            try:
                search_input = WebDriverWait(driver, 5).until(
                    EC.presence_of_element_located((By.ID, "experience-search"))
                )
                safe_click(driver, search_input)
                time.sleep(1.5)

                cards = driver.find_elements(By.CLASS_NAME, "ProviderExperienceModule-card")

                for card in cards:
                    try:
                        title = card.find_element(
                            By.CLASS_NAME,
                            "ProviderExperienceModule-card-title"
                        ).text.strip()

                        freq_div = card.find_element(
                            By.CLASS_NAME,
                            "ProviderExperienceModule-card-frequency"
                        )
                        target_span = freq_div.find_element(By.TAG_NAME, "span")

                        script = (
                            "return window.getComputedStyle(arguments[0], '::before')"
                            ".getPropertyValue('content');"
                        )
                        raw_content = driver.execute_script(script, target_span)

                        if raw_content and raw_content != "none":
                            frequency = raw_content.strip('"')
                        else:
                            frequency = f"Level {freq_div.get_attribute('data-level')}"

                        conditions_list.append(
                            {
                                "condition_procedure": title,
                                "treatment_frequency": frequency,
                            }
                        )
                    except:
                        continue
            except Exception:
                pass

            profile_details["procedures_and_conditions"] = conditions_list
            data["details"] = profile_details
            data["status"] = "Success"
            log(f"Sharecare: Successfully scraped {doctor_name}")
            return data

        except Exception as e:
            log(f"Sharecare: Critical error: {str(e)[:50]}")
            return data

    all_results = []
    not_found_results = [] # New list for Not Found

    output_file_path = os.path.join(output_folder, "SHARECARE_Results.json")
    not_found_file_path = os.path.join(output_folder, "SHARECARE_NotFound.json") # New file path

    try:
        with open(input_file, 'r') as f:
            lines = f.readlines()

        total = len(lines)
        log(f"Sharecare: Found {total} entries. Starting...")

        for i, line in enumerate(lines):
            if not line.strip():
                continue
            parts = line.strip().split('\t')

            if len(parts) >= 4:
                doc_number = parts[0]
                doc_name = parts[1]
                doc_city = parts[2]
                doc_state = parts[3]
                doc_spec = parts[4] if len(parts) >= 5 else ""

                log(f"Sharecare: [{i+1}/{total}] Processing {doc_name}")
                result = scrape_doctor(driver, doc_name, doc_city, doc_state)

                result["doctor_number"] = doc_number
                result["doctor_name"] = doc_name
                result["city"] = doc_city
                result["state"] = doc_state
                result["specialty"] = doc_spec

                # Append to main results
                all_results.append(result)

                # Save main results
                with open(output_file_path, 'w', encoding='utf-8') as json_file:
                    json.dump(all_results, json_file, indent=4, ensure_ascii=False)

                # NEW: Check if not found, append to separate list and save
                if result.get("status") == "DOCTOR NOT FOUND":
                    not_found_results.append(result)
                    with open(not_found_file_path, 'w', encoding='utf-8') as nf_file:
                        json.dump(not_found_results, nf_file, indent=4, ensure_ascii=False)

            else:
                log(f"Sharecare: Skipping line {i+1} (bad format)")

        log("Sharecare: JOB COMPLETE")
        return output_file_path, not_found_file_path

    except Exception as e:
        log(f"Sharecare: Fatal Error: {e}")
        raise
    finally:
        try:
            driver.quit()
        except:
            pass


def run_vitals(input_file, output_folder, headless, log, debug_unmatched=False):
    log("Vitals: Initializing Anti-Detect Browser...")

    options = uc.ChromeOptions()
    prefs = {"profile.managed_default_content_settings.images": 2}
    options.add_experimental_option("prefs", prefs)
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-gpu")
    options.add_argument(
        "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )

    if headless:
        options.add_argument("--headless=new")
        options.add_argument("--window-size=1920,1080")
    else:
        options.add_argument("--start-maximized")

    try:
        driver = uc.Chrome(options=options)
    except Exception as e:
        log(f"Vitals: Could not start Chrome: {e}")
        raise

    MAX_CARDS_TO_CHECK = 300

    def safe_click(driver, element):
        try:
            driver.execute_script(
                "arguments[0].scrollIntoView({block: 'center'});", element
            )
            time.sleep(0.3)
            element.click()
        except Exception:
            try:
                driver.execute_script("arguments[0].click();", element)
            except:
                pass

    def human_type(element, text):
        try:
            element.send_keys(Keys.CONTROL + "a")
            element.send_keys(Keys.DELETE)
            time.sleep(0.1)
            for char in text:
                element.send_keys(char)
                time.sleep(random.uniform(0.04, 0.12))
        except:
            try:
                element.send_keys(text)
            except:
                pass

    def clean_ui_obstacles(driver):
        try:
            try:
                cookie_btn = driver.find_element(By.ID, "onetrust-accept-btn-handler")
                driver.execute_script("arguments[0].click();", cookie_btn)
                time.sleep(0.5)
            except:
                pass

            overlays = driver.find_elements(
                By.CSS_SELECTOR,
                "button[class*='close'], .modal-close, .webmd-modal__close, [aria-label='Close']"
            )
            for overlay in overlays:
                if overlay.is_displayed():
                    driver.execute_script("arguments[0].click();", overlay)
                    time.sleep(0.5)
        except:
            pass

    def check_cloudflare(driver):
        if (
            "blocked" in driver.title.lower()
            or "access denied" in driver.title.lower()
            or "challenge" in driver.current_url
        ):
            log("Vitals: CLOUDFLARE BLOCK DETECTED")
            messagebox.showwarning(
                "Blocked",
                "Cloudflare Block Detected on Vitals.\n"
                "Solve any challenge in the opened browser then click OK."
            )
            log("Vitals: Resuming after Cloudflare...")
            return True
        return False

    def scrape_doctor(driver, doctor_name, city, state):
        data = {"doctor_name": doctor_name, "status": "Failed", "details": {}}
        target_last_name = doctor_name.split()[-1].lower() if doctor_name else ""

        checked_names = []
        seen_names = set()
        names_checked = 0

        try:
            driver.get("https://www.vitals.com")
            time.sleep(2)
            clean_ui_obstacles(driver)
            check_cloudflare(driver)

            search_success = False

            try:
                search_selectors = [
                    "//input[contains(@placeholder, 'condition')]",
                    "//input[contains(@placeholder, 'Specialty')]",
                    "//input[contains(@class, 'webmd-input__inner')]",
                    "//form[@role='search']//input[@type='text']"
                ]

                name_input = None
                for xpath in search_selectors:
                    try:
                        name_input = WebDriverWait(driver, 1.5).until(
                            EC.element_to_be_clickable((By.XPATH, xpath))
                        )
                        if name_input:
                            break
                    except:
                        continue

                if name_input:
                    human_type(name_input, doctor_name)
                    time.sleep(0.5)

                    try:
                        loc_input = driver.find_element(
                            By.XPATH,
                            "//input[@placeholder='Location' or contains(@class, 'location-input')]"
                        )
                        loc_input.send_keys(Keys.CONTROL + "a")
                        loc_input.send_keys(Keys.DELETE)
                        time.sleep(0.5)
                        human_type(loc_input, f"{city}, {state}")
                        time.sleep(1.5)
                        loc_input.send_keys(Keys.RETURN)
                    except:
                        name_input.send_keys(Keys.RETURN)

                    search_success = True
                    log(f"Vitals: Searching {doctor_name}")
            except Exception:
                pass

            if not search_success:
                log("Vitals: Search bar hidden. Using direct URL...")
                clean_name = doctor_name.replace(" ", "+")
                clean_loc = f"{city}, {state}".replace(" ", "+").replace(",", "%2C")
                direct_url = (
                    f"https://www.vitals.com/search?q={clean_name}&location={clean_loc}"
                )
                driver.get(direct_url)
                time.sleep(2)

            try:
                WebDriverWait(driver, 10).until(
                    lambda d: d.find_elements(By.CLASS_NAME, "provider-card.basic")
                    or "found nothing" in d.page_source.lower()
                    or "0 results" in d.page_source.lower()
                )
            except TimeoutException:
                if check_cloudflare(driver):
                    return data, names_checked, checked_names
                log("Vitals: No results loaded.")
                data["status"] = "DOCTOR NOT FOUND"
                return data, names_checked, checked_names

            profile_found = False
            scroll_steps = 0

            while True:
                cards = driver.find_elements(By.CLASS_NAME, "provider-card.basic")
                if not cards:
                    break

                for card in cards:
                    try:
                        try:
                            name_el = card.find_element(By.CSS_SELECTOR, "a, h3, .provider-name")
                            candidate_name = name_el.text.strip()
                        except:
                            candidate_name = card.text.strip().split("\n")[0].strip()
                    except:
                        candidate_name = ""

                    if candidate_name and candidate_name not in seen_names:
                        seen_names.add(candidate_name)
                        checked_names.append(candidate_name)
                        names_checked += 1

                    if target_last_name and target_last_name in card.text.lower():
                        try:
                            link = card.find_element(By.TAG_NAME, "a")
                        except:
                            try:
                                link = card.find_element(By.CSS_SELECTOR, ".cta-button")
                            except:
                                link = None

                        if link is not None:
                            safe_click(driver, link)
                            profile_found = True
                            log("Vitals: Match found. Opening profile...")
                            break

                if profile_found:
                    break

                if names_checked >= MAX_CARDS_TO_CHECK:
                    log(f"Vitals: Reached max candidates checked ({MAX_CARDS_TO_CHECK}). Stopping search.")
                    break

                scroll_steps += 1
                if scroll_steps >= 20:
                    log(f"Vitals: Reached scroll limit ({scroll_steps} steps).")
                    break

                try:
                    driver.execute_script("window.scrollBy(0, 1000);")
                    time.sleep(1.5)
                    if "found nothing" in driver.page_source.lower():
                        break
                except:
                    break

            if not profile_found:
                data["status"] = "DOCTOR NOT FOUND"
                return data, names_checked, checked_names

            WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.CLASS_NAME, "quickfacts-card"))
            )
            clean_ui_obstacles(driver)

            rating = 0.0
            reviews = 0
            years_exp = 0
            specialties = []

            try:
                rating_text = driver.find_element(
                    By.CSS_SELECTOR, ".quickfacts-card .rating-value"
                ).text.strip()
                try:
                    rating = float(rating_text)
                except:
                    rating = 0.0
            except:
                pass

            try:
                rev_text = driver.find_element(
                    By.CSS_SELECTOR, ".quickfacts-card .rating-links"
                ).text.strip()
                nums = re.findall(r"\d+", rev_text)
                reviews = int(nums[0]) if nums else 0
            except:
                pass

            try:
                icon = driver.find_element(By.CSS_SELECTOR, ".icons-calendar-o")
                exp_text = icon.find_element(By.XPATH, "./..").text
                nums = re.findall(r"\d+", exp_text)
                years_exp = int(nums[0]) if nums else 0
            except:
                pass

            try:
                driver.execute_script("window.scrollBy(0, 500);")
                try:
                    spec_list = driver.find_element(
                        By.ID, "specialty-expertise"
                    ).find_elements(By.TAG_NAME, "li")
                except:
                    spec_list = driver.find_element(
                        By.CLASS_NAME, "specialty-expertise"
                    ).find_elements(By.TAG_NAME, "li")
                specialties = [
                    li.text.strip() for li in spec_list if li.text.strip()
                ]
            except:
                pass

            data["details"] = {
                "rating": rating,
                "reviews": reviews,
                "years_experience": years_exp,
                "areas_of_expertise": specialties,
            }
            data["status"] = "Success"
            log(f"Vitals: Success for {doctor_name}")
            return data, names_checked, checked_names

        except Exception as e:
            log(f"Vitals: Process Error: {str(e)[:50]}")
            return data, names_checked, checked_names

    all_results = []
    not_found_results = [] # New list for Not Found
    unmatched_lists = []

    output_file_path = os.path.join(output_folder, "VITALS_Results.json")
    not_found_file_path = os.path.join(output_folder, "VITALS_NotFound.json") # New file path
    unmatched_output_path = None

    try:
        with open(input_file, 'r') as f:
            lines = f.readlines()

        total = len(lines)
        log(f"Vitals: Found {total} entries. Starting...")

        for i, line in enumerate(lines):
            if not line.strip():
                continue
            parts = line.strip().split('\t')

            if len(parts) >= 4:
                doc_id = parts[0]
                name = parts[1]
                city = parts[2]
                state = parts[3]
                specialty = parts[4] if len(parts) >= 5 else ""

                log(f"Vitals: [{i+1}/{total}] Processing {name}")
                res, names_checked, checked_names = scrape_doctor(driver, name, city, state)

                res["doctor_number"] = doc_id
                res["doctor_name"] = name
                res["city"] = city
                res["state"] = state
                res["specialty"] = specialty
                res["names_checked"] = names_checked

                all_results.append(res)

                # Save Main Results
                with open(output_file_path, 'w', encoding='utf-8') as f_out:
                    json.dump(all_results, f_out, indent=4)

                # NEW: Check if not found, append to separate list and save
                if res.get("status") == "DOCTOR NOT FOUND":
                    not_found_results.append(res)
                    with open(not_found_file_path, 'w', encoding='utf-8') as nf_file:
                        json.dump(not_found_results, nf_file, indent=4)

                # Existing Debug Unmatched Logic
                if debug_unmatched and res.get("status") == "DOCTOR NOT FOUND":
                    unmatched_lists.append({
                        "doctor_number": doc_id,
                        "doctor_name": name,
                        "city": city,
                        "state": state,
                        "specialty": specialty,
                        "names_checked": names_checked,
                        "candidate_names": checked_names,
                    })

                time.sleep(random.uniform(4, 7))
            else:
                log(f"Vitals: Skipping line {i+1} (bad format)")

        if debug_unmatched:
            unmatched_output_path = os.path.join(output_folder, "VITALS_UnmatchedLists.json")
            with open(unmatched_output_path, 'w', encoding='utf-8') as f_unmatched:
                json.dump(unmatched_lists, f_unmatched, indent=4)
            if unmatched_lists:
                log(f"Vitals: Saved unmatched candidate lists to {unmatched_output_path} ({len(unmatched_lists)} doctors)")
            else:
                log(f"Vitals: Created {unmatched_output_path} (no unmatched doctors in this run).")

        log("Vitals: JOB COMPLETE")
        return output_file_path, not_found_file_path, unmatched_output_path

    except Exception as e:
        log(f"Vitals: Fatal Error: {e}")
        raise
    finally:
        try:
            driver.quit()
        except:
            pass

def run_webmd(input_file, output_folder, headless, log):
    log("WebMD: Initializing Anti-Detect Browser...")

    options = uc.ChromeOptions()
    prefs = {"profile.managed_default_content_settings.images": 2}
    options.add_experimental_option("prefs", prefs)
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-gpu")
    options.add_argument(
        "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )

    if headless:
        options.add_argument("--headless=new")
        options.add_argument("--window-size=1920,1080")
    else:
        options.add_argument("--start-maximized")

    try:
        driver = uc.Chrome(options=options)
        try:
            driver.command_executor.set_timeout(30)
        except Exception:
            pass
        driver.set_page_load_timeout(30)
        driver.set_script_timeout(30)

    except Exception as e:
        log(f"WebMD: Could not start Chrome: {e}")
        raise

    def safe_click(driver, element):
        try:
            driver.execute_script(
                "arguments[0].scrollIntoView({block: 'center'});", element
            )
            time.sleep(0.3)
            element.click()
        except Exception:
            try:
                driver.execute_script("arguments[0].click();", element)
            except:
                pass

    def human_type(element, text):
        try:
            try:
                element.click()
            except:
                pass
            try:
                element.clear()
            except:
                element.send_keys(Keys.CONTROL, "a")
                element.send_keys(Keys.DELETE)
            element.send_keys(text)
        except Exception:
            try:
                element.send_keys(text)
            except:
                pass

    def clean_ui_obstacles(driver):
        try:
            try:
                cookie_btn = driver.find_element(By.ID, "onetrust-accept-btn-handler")
                driver.execute_script("arguments[0].click();", cookie_btn)
                time.sleep(0.5)
            except:
                pass
            overlays = driver.find_elements(
                By.CSS_SELECTOR,
                "button[class*='close'], .modal-close, .webmd-modal__close, [aria-label='Close']"
            )
            for overlay in overlays:
                if overlay.is_displayed():
                    driver.execute_script("arguments[0].click();", overlay)
                    time.sleep(0.5)
        except:
            pass

    def check_cloudflare(driver):
        if (
            "blocked" in driver.title.lower()
            or "access denied" in driver.title.lower()
            or "challenge" in driver.current_url
        ):
            log("WebMD: CLOUDFLARE BLOCK DETECTED")
            messagebox.showwarning(
                "Blocked",
                "Cloudflare Block Detected on WebMD.\n"
                "Solve any challenge in the opened browser then click OK."
            )
            log("WebMD: Resuming after Cloudflare...")
            return True
        return False

    def extract_last_name(full_name: str) -> str:
        if not full_name:
            return ""
        name = full_name.strip()
        name = re.sub(r'^(Dr\.?|Doctor)\s+', '', name, flags=re.IGNORECASE)
        name = name.split(',')[0].strip()
        parts = name.split()
        if not parts:
            return ""
        return parts[-1].lower()

    def scrape_doctor(driver, doctor_name, city, state, specialty):
        data = {"doctor_name": doctor_name, "status": "Failed", "details": {}}
        target_last_name = extract_last_name(doctor_name)

        try:
            log(f"WebMD: Opening search page for {doctor_name}")
            driver.get("https://doctor.webmd.com/")
            time.sleep(2)
            clean_ui_obstacles(driver)
            check_cloudflare(driver)

            log("WebMD: Waiting for search input")
            search_input = WebDriverWait(driver, 10).until(
                EC.element_to_be_clickable((By.ID, "searchkeywords_desktop"))
            )

            query = f"{doctor_name}, {specialty}, {city}, {state}"
            log(f"WebMD: Typing query: {query}")
            human_type(search_input, query)
            search_input.send_keys(Keys.RETURN)
            time.sleep(2)

            try:
                WebDriverWait(driver, 10).until(
                    lambda d: d.find_elements(By.CSS_SELECTOR, "li.basic")
                    or "0 results" in d.page_source.lower()
                    or "found nothing" in d.page_source.lower()
                )
            except TimeoutException:
                if check_cloudflare(driver):
                    return data
                log("WebMD: No results loaded (timeout).")
                data["status"] = "DOCTOR NOT FOUND"
                return data

            if not target_last_name:
                log("WebMD: No last name in input; cannot match doctor.")
                data["status"] = "DOCTOR NOT FOUND"
                return data

            profile_opened = False
            last_count = -1
            MAX_SCROLLS = 5
            scrolls = 0

            log("WebMD: Scanning search results")
            while scrolls < MAX_SCROLLS:
                cards = driver.find_elements(By.CSS_SELECTOR, "li.basic")
                if not cards:
                    break

                if len(cards) == last_count:
                    break
                last_count = len(cards)

                for card in cards:
                    try:
                        name_el = card.find_element(By.CSS_SELECTOR, ".prov-name")
                        prov_name = name_el.text.strip()
                    except Exception:
                        continue

                    if not prov_name:
                        continue

                    prov_last = extract_last_name(prov_name)

                    if prov_last == target_last_name:
                        log(f"WebMD: Matched last name '{target_last_name}' -> {prov_name}")
                        try:
                            view_profile = card.find_element(
                                By.CSS_SELECTOR, ".readmore[role='button']"
                            )
                        except Exception:
                            try:
                                view_profile = card.find_element(By.CSS_SELECTOR, ".prov-name")
                            except Exception:
                                view_profile = None

                        if view_profile is None:
                            log("WebMD: Could not find View Profile / name link.")
                            continue

                        safe_click(driver, view_profile)
                        time.sleep(2)
                        profile_opened = True
                        break

                if profile_opened:
                    break

                driver.execute_script("window.scrollBy(0, 1200);")
                scrolls += 1
                time.sleep(1.0)

            if not profile_opened:
                log("WebMD: No result with matching last name found.")
                data["status"] = "DOCTOR NOT FOUND"
                return data

            rating = 0.0
            reviews = 0
            years_exp = 0

            try:
                rating_text = driver.find_element(
                    By.CSS_SELECTOR, ".avg-ratings"
                ).text.strip()
                try:
                    rating = float(rating_text)
                except Exception:
                    rating = 0.0
            except Exception:
                pass

            try:
                reviews_text = driver.find_element(
                    By.CSS_SELECTOR, ".webmd-rate--number"
                ).text.strip()
                nums = re.findall(r"\d+", reviews_text)
                reviews = int(nums[0]) if nums else 0
            except Exception:
                pass

            try:
                exp_span = driver.find_element(By.CSS_SELECTOR, ".years-of-exp span")
            except Exception:
                exp_span = None

            if exp_span is not None:
                try:
                    exp_text = exp_span.text.strip()
                    digits = re.findall(r"\d+", exp_text)
                    years_exp = int(digits[0]) if digits else 0
                except Exception:
                    years_exp = 0
            else:
                years_exp = 0

            try:
                btn_proc = driver.find_element(By.CSS_SELECTOR, "button.expand-button.procedure")
                safe_click(driver, btn_proc)
                time.sleep(1)
            except Exception:
                pass
            procedures = [
                item.text.strip()
                for item in driver.find_elements(By.CSS_SELECTOR, ".remaining-items li span")
                if item.text.strip()
            ]

            try:
                btn_cond = driver.find_element(By.CSS_SELECTOR, "button.expand-button.condition")
                safe_click(driver, btn_cond)
                time.sleep(1)
            except Exception:
                pass
            conditions = [
                item.text.strip()
                for item in driver.find_elements(By.CSS_SELECTOR, ".remaining-items li span")
                if item.text.strip()
            ]

            data["details"] = {
                "rating": rating,
                "reviews": reviews,
                "years_experience": years_exp,
                "procedures": procedures,
                "conditions": conditions,
            }
            data["status"] = "Success"
            log(f"WebMD: Success for {doctor_name}")
            return data

        except Exception as e:
            log(f"WebMD: Process Error: {str(e)[:200]}")
            return data

    all_results = []
    not_found_results = [] # New list for Not Found
    output_file_path = os.path.join(output_folder, "WEBMD_Results.json")
    not_found_file_path = os.path.join(output_folder, "WEBMD_NotFound.json") # New file path

    try:
        with open(input_file, 'r') as f:
            lines = f.readlines()

        total = len(lines)
        log(f"WebMD: Found {total} entries. Starting...")

        for i, line in enumerate(lines):
            if not line.strip():
                continue
            parts = line.strip().split('\t')

            if len(parts) >= 5:
                doc_id, name, city, state, specialty = (
                    parts[0],
                    parts[1],
                    parts[2],
                    parts[3],
                    parts[4],
                )

                log(f"WebMD: [{i+1}/{total}] Processing {name}")
                res = scrape_doctor(driver, name, city, state, specialty)

                res["doctor_number"] = doc_id
                res["doctor_name"] = name
                res["city"] = city
                res["state"] = state
                res["specialty"] = specialty

                all_results.append(res)

                # Save Main Results
                with open(output_file_path, 'w', encoding='utf-8') as f_out:
                    json.dump(all_results, f_out, indent=4)

                # NEW: Check if not found, append to separate list and save
                if res.get("status") == "DOCTOR NOT FOUND":
                    not_found_results.append(res)
                    with open(not_found_file_path, 'w', encoding='utf-8') as nf_file:
                        json.dump(not_found_results, nf_file, indent=4)

                if res.get("status") == "Success":
                    delay = random.uniform(4, 7)
                else:
                    delay = random.uniform(2, 4)
                time.sleep(delay)
            else:
                log(f"WebMD: Skipping line {i+1} (bad format)")

        log("WebMD: JOB COMPLETE")
        return output_file_path, not_found_file_path

    except Exception as e:
        log(f"WebMD: Fatal Error: {e}")
        raise
    finally:
        try:
            driver.quit()
        except:
            pass


# ==============================================================================
#  MODERN UI (REFACTORED)
# ==============================================================================

class MultiScraperApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Medical Intelligence Suite")
        self.root.geometry("1100x750")
        self.root.minsize(1000, 700)
        
        # Colors - Modern Slate & Blue Theme
        self.colors = {
            "bg": "#F0F2F5",            # Light Grey Background
            "sidebar": "#FFFFFF",       # White Sidebar
            "header": "#0F172A",        # Dark Slate Header
            "text_light": "#F8FAFC",    # White Text
            "text_dark": "#334155",     # Slate Grey Text
            "primary": "#2563EB",       # Bright Blue
            "success": "#10B981",       # Green
            "warning": "#F59E0B",       # Orange/Yellow
            "card_border": "#E2E8F0"    # Subtle Border
        }

        self.root.configure(bg=self.colors["bg"])
        self.setup_styles()

        # Variables
        self.chk_sharecare = BooleanVar(value=True)
        self.chk_vitals = BooleanVar(value=True)
        self.chk_webmd = BooleanVar(value=True)
        self.headless_var = BooleanVar(value=True)
        self.vitals_debug_var = BooleanVar(value=False)
        self.status_var = tk.StringVar(value="Ready to initialize.")
        self.is_running = False

        self.build_ui()

    def setup_styles(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except:
            pass
        
        # General Defaults
        style.configure(".", background=self.colors["bg"], foreground=self.colors["text_dark"], font=("Segoe UI", 10))
        
        # Header Style
        style.configure("Header.TFrame", background=self.colors["header"])
        style.configure("Header.TLabel", background=self.colors["header"], foreground=self.colors["text_light"], font=("Segoe UI", 16, "bold"))
        style.configure("SubHeader.TLabel", background=self.colors["header"], foreground="#94A3B8", font=("Segoe UI", 10))

        # Card Style (White Boxes)
        style.configure("Card.TFrame", background=self.colors["sidebar"], relief="solid", borderwidth=1, bordercolor=self.colors["card_border"])
        style.configure("CardTitle.TLabel", background=self.colors["sidebar"], foreground=self.colors["header"], font=("Segoe UI", 11, "bold"))
        style.configure("CardContent.TLabel", background=self.colors["sidebar"])
        
        # Inputs & Buttons
        style.configure("TEntry", padding=5, relief="flat", fieldbackground="#F8FAFC", borderwidth=1)
        
        # Primary Action Button
        style.configure("Primary.TButton", 
                        font=("Segoe UI", 11, "bold"), 
                        background=self.colors["primary"], 
                        foreground="white", 
                        borderwidth=0, 
                        padding=10)
        style.map("Primary.TButton", 
                  background=[("active", "#1D4ED8"), ("disabled", "#94A3B8")])

        # Secondary Button (Browse)
        style.configure("Secondary.TButton",
                        font=("Segoe UI", 9),
                        background="#E2E8F0",
                        foreground=self.colors["header"],
                        borderwidth=0,
                        padding=5)
        style.map("Secondary.TButton", background=[("active", "#CBD5E1")])

        # Checkbuttons
        style.configure("TCheckbutton", background=self.colors["sidebar"], font=("Segoe UI", 10))

        # Progress Bar
        style.configure("Horizontal.TProgressbar", background=self.colors["success"], troughcolor="#E2E8F0", borderwidth=0)

    def build_ui(self):
        # -- Top Header --
        header_frame = ttk.Frame(self.root, style="Header.TFrame", padding=(20, 15))
        header_frame.pack(fill="x")
        
        ttk.Label(header_frame, text="Medical Intelligence Scraper", style="Header.TLabel").pack(anchor="w")
        ttk.Label(header_frame, text="Automated Data Extraction Suite • Sharecare • Vitals • WebMD", style="SubHeader.TLabel").pack(anchor="w")

        # -- Main Content Container --
        content_frame = ttk.Frame(self.root, padding=20)
        content_frame.pack(fill="both", expand=True)

        # -- Layout Grid (Left Sidebar / Right Main) --
        content_frame.columnconfigure(0, weight=0) # Sidebar fixed width
        content_frame.columnconfigure(1, weight=1) # Main area expands
        content_frame.rowconfigure(0, weight=1)

        self.build_sidebar(content_frame)
        self.build_main_area(content_frame)

        # -- Footer Status Bar --
        footer = ttk.Frame(self.root, style="Card.TFrame", padding=(15, 5))
        footer.pack(fill="x", side="bottom")
        
        self.status_label = ttk.Label(footer, textvariable=self.status_var, style="CardContent.TLabel", font=("Consolas", 9))
        self.status_label.pack(side="left")

        self.progress = ttk.Progressbar(footer, mode="indeterminate", length=200, style="Horizontal.TProgressbar")
        self.progress.pack(side="right")

    def build_sidebar(self, parent):
        sidebar = ttk.Frame(parent, width=320)
        sidebar.grid(row=0, column=0, sticky="nsew", padx=(0, 20))
        
        # 1. File IO Card
        io_card = ttk.Frame(sidebar, style="Card.TFrame", padding=15)
        io_card.pack(fill="x", pady=(0, 15))
        
        ttk.Label(io_card, text="Data Configuration", style="CardTitle.TLabel").pack(anchor="w", pady=(0, 10))
        
        ttk.Label(io_card, text="Input File (.txt)", style="CardContent.TLabel", font=("Segoe UI", 9)).pack(anchor="w")
        inp_frame = ttk.Frame(io_card, style="Card.TFrame") # Helper frame for alignment
        inp_frame.pack(fill="x", pady=(2, 10))
        self.entry_input = ttk.Entry(inp_frame)
        self.entry_input.pack(side="left", fill="x", expand=True, padx=(0, 5))
        ttk.Button(inp_frame, text="...", width=3, style="Secondary.TButton", command=self.select_input).pack(side="right")

        ttk.Label(io_card, text="Output Folder", style="CardContent.TLabel", font=("Segoe UI", 9)).pack(anchor="w")
        out_frame = ttk.Frame(io_card, style="Card.TFrame")
        out_frame.pack(fill="x", pady=(2, 0))
        self.entry_output = ttk.Entry(out_frame)
        self.entry_output.pack(side="left", fill="x", expand=True, padx=(0, 5))
        ttk.Button(out_frame, text="...", width=3, style="Secondary.TButton", command=self.select_output).pack(side="right")

        # 2. Targets Card
        target_card = ttk.Frame(sidebar, style="Card.TFrame", padding=15)
        target_card.pack(fill="x", pady=(0, 15))
        
        ttk.Label(target_card, text="Target Sources", style="CardTitle.TLabel").pack(anchor="w", pady=(0, 10))
        
        ttk.Checkbutton(target_card, text="Sharecare.com", variable=self.chk_sharecare).pack(anchor="w", pady=2)
        ttk.Checkbutton(target_card, text="Vitals.com", variable=self.chk_vitals).pack(anchor="w", pady=2)
        ttk.Checkbutton(target_card, text="WebMD.com", variable=self.chk_webmd).pack(anchor="w", pady=2)

        # 3. Settings Card
        settings_card = ttk.Frame(sidebar, style="Card.TFrame", padding=15)
        settings_card.pack(fill="x", pady=(0, 15))
        
        ttk.Label(settings_card, text="Advanced Settings", style="CardTitle.TLabel").pack(anchor="w", pady=(0, 10))
        
        ttk.Checkbutton(settings_card, text="Headless Mode (Hidden Browser)", variable=self.headless_var).pack(anchor="w", pady=2)
        ttk.Checkbutton(settings_card, text="Log unmatched Vitals candidates", variable=self.vitals_debug_var).pack(anchor="w", pady=2)

        # 4. Action Button
        self.btn_start = ttk.Button(sidebar, text="START EXTRACTION", style="Primary.TButton", command=self.start_thread)
        self.btn_start.pack(fill="x", pady=(10, 0))

    def build_main_area(self, parent):
        main_area = ttk.Frame(parent)
        main_area.grid(row=0, column=1, sticky="nsew")
        
        # Log Window Container with Card style
        log_frame = ttk.Frame(main_area, style="Card.TFrame", padding=1) # 1px padding for border effect
        log_frame.pack(fill="both", expand=True)
        
        # Header for Log
        log_header = ttk.Frame(log_frame, style="Card.TFrame", padding=(10, 5))
        log_header.pack(fill="x")
        ttk.Label(log_header, text="Process Terminal", style="CardTitle.TLabel", font=("Segoe UI", 10)).pack(side="left")
        
        # Actual Text Widget - Dark Theme
        self.log_area = scrolledtext.ScrolledText(
            log_frame,
            width=80,
            height=30,
            state='disabled',
            font=("Consolas", 10),
            bg="#1E293B",  # Dark Slate Blue/Grey
            fg="#E2E8F0",  # Off White text
            insertbackground="white",
            relief="flat",
            padx=10,
            pady=10
        )
        self.log_area.pack(fill="both", expand=True)

    # --------------------------------------------------------------------------
    #  Logic Methods (Connects UI to Scraper)
    # --------------------------------------------------------------------------

    def log(self, msg):
        timestamp = time.strftime('%H:%M:%S')
        self.log_area.config(state='normal')
        self.log_area.insert(tk.END, f"[{timestamp}] {msg}\n")
        self.log_area.see(tk.END)
        self.log_area.config(state='disabled')
        self.status_var.set(f"Busy: {msg[:60]}...")
        self.root.update_idletasks()

    def select_input(self):
        file = filedialog.askopenfilename(filetypes=[("Text Files", "*.txt")])
        if file:
            self.entry_input.delete(0, tk.END)
            self.entry_input.insert(0, file)

    def select_output(self):
        folder = filedialog.askdirectory()
        if folder:
            self.entry_output.delete(0, tk.END)
            self.entry_output.insert(0, folder)

    def start_thread(self):
        if self.is_running:
            return

        input_file = self.entry_input.get().strip()
        output_folder = self.entry_output.get().strip()

        if not input_file or not output_folder:
            messagebox.showerror("Missing Info", "Please select input file and output folder.")
            return

        if not (self.chk_sharecare.get() or self.chk_vitals.get() or self.chk_webmd.get()):
            messagebox.showwarning("No Target", "Select at least one site to scrape.")
            return

        self.is_running = True
        self.btn_start.state(["disabled"])
        self.status_var.set("Initializing batch job...")
        self.progress.start(10)

        thread = threading.Thread(
            target=self.run_selected,
            args=(input_file, output_folder, self.headless_var.get()),
            daemon=True,
        )
        thread.start()

    def run_selected(self, input_file, output_folder, headless):
        results = []
        errors = []

        try:
            if self.chk_sharecare.get():
                try:
                    # Updated to capture tuple return (main path, not found path)
                    path_main, path_nf = run_sharecare(input_file, output_folder, headless, self.log)
                    results.append(f"Sharecare: {os.path.basename(path_main)}")
                    results.append(f"Sharecare Not Found: {os.path.basename(path_nf)}")
                except Exception as e:
                    errors.append(f"Sharecare: {e}")

            if self.chk_vitals.get():
                try:
                    # Updated to capture 3 returns
                    vitals_main, vitals_nf, vitals_unmatched = run_vitals(
                        input_file, output_folder, headless, self.log,
                        debug_unmatched=self.vitals_debug_var.get()
                    )
                    results.append(f"Vitals: {os.path.basename(vitals_main)}")
                    results.append(f"Vitals Not Found: {os.path.basename(vitals_nf)}")
                    if vitals_unmatched:
                        results.append(f"Vitals Candidates: {os.path.basename(vitals_unmatched)}")
                except Exception as e:
                    errors.append(f"Vitals: {e}")

            if self.chk_webmd.get():
                try:
                    # Updated to capture tuple return
                    path_main, path_nf = run_webmd(input_file, output_folder, headless, self.log)
                    results.append(f"WebMD: {os.path.basename(path_main)}")
                    results.append(f"WebMD Not Found: {os.path.basename(path_nf)}")
                except Exception as e:
                    errors.append(f"WebMD: {e}")

        finally:
            def finish():
                self.is_running = False
                self.btn_start.state(["!disabled"])
                self.status_var.set("Job Completed.")
                self.progress.stop()

                if results:
                    msg = "Scraping Success:\n\n" + "\n".join(results)
                    if errors:
                        msg += "\n\nErrors:\n" + "\n".join(errors)
                    messagebox.showinfo("Result", msg)
                elif errors:
                    messagebox.showwarning("Errors", "\n".join(errors))

            self.root.after(0, finish)

if __name__ == "__main__":
    root = tk.Tk()
    app = MultiScraperApp(root)
    root.mainloop()