import sys
import threading
import json
import time
import random
import os
import re

import tkinter as tk
from tkinter import filedialog, scrolledtext, messagebox, Checkbutton, BooleanVar

# Selenium / browser stuff
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException

from webdriver_manager.chrome import ChromeDriverManager
import undetected_chromedriver as uc


# =========================
# SHARECARE SCRAPER (site1)
# =========================

def run_sharecare(input_file, output_folder, headless, log):
    log("Sharecare: Initializing Optimized Browser...")

    options = webdriver.ChromeOptions()

    # 1. Image Blocking (Huge Speed Boost)
    prefs = {"profile.managed_default_content_settings.images": 2}
    options.add_experimental_option("prefs", prefs)

    # 2. Anti-Detection Flags
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option('useAutomationExtension', False)

    # 3. Headless Toggle
    if headless:
        options.add_argument("--headless=new")
        options.add_argument("--window-size=1920,1080")
    else:
        options.add_argument("--start-maximized")

    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=options)

    def safe_click(driver, element):
        """Forces a click using JS if standard click fails"""
        try:
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
            time.sleep(0.2)
            element.click()
        except Exception:
            driver.execute_script("arguments[0].click();", element)

    def scrape_doctor(driver, doctor_name, city, state):
        data = {
            "doctor_name": doctor_name,
            "status": "Failed",
            "details": {}
        }

        try:
            # Step 1: Open Sharecare
            driver.get("https://providers.sharecare.com/find-a-doctor")

            # Fast Cookie handling (only waits 1 sec max)
            try:
                btn = WebDriverWait(driver, 1).until(
                    EC.element_to_be_clickable((By.ID, "onetrust-accept-btn-handler"))
                )
                btn.click()
            except:
                pass

            # Step 2: Search
            try:
                name_input = WebDriverWait(driver, 10).until(
                    EC.visibility_of_element_located((By.ID, "what"))
                )
                location_input = driver.find_element(By.ID, "where")

                name_input.clear()
                name_input.send_keys(doctor_name)

                location_input.clear()
                location_input.send_keys(f"{city}, {state}")

                # Small wait for auto-complete to populate (critical for Sharecare)
                time.sleep(1)
                location_input.send_keys(Keys.RETURN)

                # Wait for EITHER results OR "0 results" message
                WebDriverWait(driver, 10).until(
                    lambda d: d.find_elements(By.CSS_SELECTOR, ".ProviderCard, .ProviderCardAlternative") or
                              d.find_elements(By.CLASS_NAME, "ProviderResultsPage-title")
                )

            except TimeoutException:
                log("Sharecare: Search timed out.")
                return data

            # Check for "0 results"
            page_source = driver.page_source.lower()
            if "0 result" in page_source or "no results" in page_source:
                log("Sharecare: 0 results reported.")
                data["status"] = "Not Found (0 Results)"
                return data

            # Step 3: Click FIRST Profile
            try:
                cards = driver.find_elements(By.CSS_SELECTOR, ".ProviderCard, .ProviderCardAlternative")
                if cards:
                    first_card = cards[0]
                    try:
                        link = first_card.find_element(By.TAG_NAME, "a")
                        safe_click(driver, link)
                    except:
                        safe_click(driver, first_card)

                    # Wait for profile load
                    WebDriverWait(driver, 8).until(
                        EC.presence_of_element_located(
                            (By.CLASS_NAME, "ProviderLeadStyleTwo-meta")
                        )
                    )
                else:
                    log("Sharecare: No result cards found.")
                    data["status"] = "Not Found"
                    return data
            except Exception as e:
                log(f"Sharecare: Error clicking profile: {str(e)[:50]}")
                return data

            # Step 4: Extract Basic Data
            profile_details = {}
            try:
                try:
                    rating = driver.find_element(
                        By.XPATH,
                        "//div[contains(@class, 'ProviderLeadStyleTwo-count')]"
                    ).get_attribute("textContent").strip().split()[0]
                except:
                    rating = "N/A"

                try:
                    meta = driver.find_element(
                        By.CLASS_NAME, "ProviderLeadStyleTwo-meta"
                    ).text.strip()
                    if "Age" in meta:
                        parts = meta.split(' Age ')
                        specialty = parts[0].strip()
                        age = f"Age {parts[1].strip()}" if len(parts) > 1 else "Unknown"
                    else:
                        specialty = meta
                        age = "Unknown"
                except:
                    specialty = "Unknown"
                    age = "Unknown"

                try:
                    years_exp = driver.find_element(
                        By.CLASS_NAME, "ProviderLeadStyleTwo-experience"
                    ).text.strip()
                except:
                    years_exp = "N/A"

                profile_details = {
                    "rating": rating,
                    "age": age,
                    "specialty": specialty,
                    "years_experience": years_exp
                }
            except Exception:
                pass

            # Step 5: Extract Conditions
            conditions_list = []
            try:
                search_input = WebDriverWait(driver, 5).until(
                    EC.presence_of_element_located((By.ID, "experience-search"))
                )
                safe_click(driver, search_input)
                time.sleep(1.5)  # Animation wait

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

                        frequency = (
                            raw_content.strip('"')
                            if (raw_content and raw_content != "none")
                            else f"Level {freq_div.get_attribute('data-level')}"
                        )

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
    output_file_path = os.path.join(output_folder, "SHARECARE_Results.json")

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

                log(f"Sharecare: [{i+1}/{total}] Processing {doc_name}")
                result = scrape_doctor(driver, doc_name, doc_city, doc_state)
                result['doctor_number'] = doc_number
                all_results.append(result)

                with open(output_file_path, 'w', encoding='utf-8') as json_file:
                    json.dump(all_results, json_file, indent=4, ensure_ascii=False)
            else:
                log(f"Sharecare: Skipping line {i+1} (bad format)")

        log("Sharecare: JOB COMPLETE")
        return output_file_path

    except Exception as e:
        log(f"Sharecare: Fatal Error: {e}")
        raise
    finally:
        try:
            driver.quit()
        except:
            pass


# =======================
# VITALS SCRAPER (site2)
# =======================

def run_vitals(input_file, output_folder, headless, log):
    log("Vitals: Initializing Anti-Detect Browser...")

    options = uc.ChromeOptions()

    # 1. Image Blocking
    prefs = {"profile.managed_default_content_settings.images": 2}
    options.add_experimental_option("prefs", prefs)

    # 2. Stealth Flags
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-gpu")

    # 3. Force User Agent
    options.add_argument(
        "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )

    # 4. Headless Logic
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
            log("Vitals: ⚠️ CLOUDFLARE BLOCK DETECTED!")
            messagebox.showwarning(
                "Blocked",
                "Cloudflare Block Detected on Vitals.\n"
                "1. Go to Chrome.\n2. Solve CAPTCHA.\n3. Click OK here.",
            )
            log("Vitals: Resuming after Cloudflare...")
            return True
        return False

    def scrape_doctor(driver, doctor_name, city, state):
        data = {"doctor_name": doctor_name, "status": "Failed", "details": {}}
        target_last_name = doctor_name.split()[-1].lower() if doctor_name else ""

        try:
            driver.get("https://www.vitals.com")
            time.sleep(2)
            clean_ui_obstacles(driver)
            check_cloudflare(driver)

            search_success = False

            # Try multiple selectors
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

            # Fallback: direct URL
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
                    return data
                log("Vitals: No results loaded.")
                return data

            profile_found = False
            while True:
                cards = driver.find_elements(By.CLASS_NAME, "provider-card.basic")
                for card in cards:
                    if target_last_name in card.text.lower():
                        try:
                            link = card.find_element(By.TAG_NAME, "a")
                        except:
                            try:
                                link = card.find_element(By.CSS_SELECTOR, ".cta-button")
                            except:
                                continue

                        safe_click(driver, link)
                        profile_found = True
                        log("Vitals: Match found. Opening profile...")
                        break

                if profile_found:
                    break

                try:
                    driver.execute_script("window.scrollBy(0, 1000);")
                    time.sleep(1.5)
                    if "found nothing" in driver.page_source.lower():
                        break
                except:
                    break

                if len(cards) > 100:
                    break

            if not profile_found:
                data["status"] = "DOCTOR NOT FOUND"
                return data

            WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.CLASS_NAME, "quickfacts-card"))
            )
            clean_ui_obstacles(driver)

            rating, reviews, years_exp, specialties = "N/A", "0", "N/A", []

            try:
                rating = driver.find_element(
                    By.CSS_SELECTOR, ".quickfacts-card .rating-value"
                ).text.strip()
            except:
                pass

            try:
                rev_text = driver.find_element(
                    By.CSS_SELECTOR, ".quickfacts-card .rating-links"
                ).text.strip()
                nums = re.findall(r"\d+", rev_text)
                reviews = nums[0] if nums else "0"
            except:
                pass

            try:
                icon = driver.find_element(By.CSS_SELECTOR, ".icons-calendar-o")
                exp_text = icon.find_element(By.XPATH, "./..").text
                years_exp = "".join(filter(str.isdigit, exp_text))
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
            return data

        except Exception as e:
            log(f"Vitals: Process Error: {str(e)[:50]}")
            return data

    all_results = []
    output_file_path = os.path.join(output_folder, "VITALS_Results.json")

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
                doc_id, name, city, state = parts[0], parts[1], parts[2], parts[3]
                log(f"Vitals: [{i+1}/{total}] Processing {name}")
                res = scrape_doctor(driver, name, city, state)
                res['id'] = doc_id
                all_results.append(res)

                with open(output_file_path, 'w', encoding='utf-8') as f:
                    json.dump(all_results, f, indent=4)

                time.sleep(random.uniform(4, 7))
            else:
                log(f"Vitals: Skipping line {i+1} (bad format)")

        log("Vitals: JOB COMPLETE")
        return output_file_path

    except Exception as e:
        log(f"Vitals: Fatal Error: {e}")
        raise
    finally:
        try:
            driver.quit()
        except:
            pass


# =======================
# WEBMD SCRAPER (site3)
# =======================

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
            log("WebMD: ⚠️ CLOUDFLARE BLOCK DETECTED!")
            messagebox.showwarning(
                "Blocked",
                "Cloudflare Block Detected on WebMD.\n"
                "1. Go to Chrome.\n2. Solve CAPTCHA.\n3. Click OK here.",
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
            driver.get("https://doctor.webmd.com/")
            time.sleep(2)
            clean_ui_obstacles(driver)
            check_cloudflare(driver)

            search_input = WebDriverWait(driver, 10).until(
                EC.element_to_be_clickable((By.ID, "searchkeywords_desktop"))
            )
            human_type(search_input, f"{doctor_name}, {specialty}, {city}, {state}")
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
                log("WebMD: No results loaded.")
                data["status"] = "DOCTOR NOT FOUND"
                return data

            if not target_last_name:
                log("WebMD: No last name in input; cannot match doctor.")
                data["status"] = "DOCTOR NOT FOUND"
                return data

            profile_opened = False
            last_count = -1

            for _ in range(10):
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
                                By.CSS_SELECTOR,
                                ".readmore[role='button']"
                            )
                        except Exception:
                            try:
                                view_profile = card.find_element(
                                    By.CSS_SELECTOR, ".prov-name"
                                )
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
                time.sleep(1.5)

            if not profile_opened:
                log("WebMD: No result with matching last name found.")
                data["status"] = "DOCTOR NOT FOUND"
                return data

            # On profile page
            rating = "N/A"
            reviews = "0"
            try:
                rating = driver.find_element(
                    By.CSS_SELECTOR, ".avg-ratings"
                ).text.strip()
            except:
                pass

            try:
                reviews = driver.find_element(
                    By.CSS_SELECTOR, ".webmd-rate--number"
                ).text.strip()
            except:
                pass

            # Procedures
            try:
                btn_proc = driver.find_element(
                    By.CSS_SELECTOR, "button.expand-button.procedure"
                )
                safe_click(driver, btn_proc)
                time.sleep(1)
            except:
                pass
            procedures = [
                item.text.strip()
                for item in driver.find_elements(
                    By.CSS_SELECTOR, ".remaining-items li span"
                )
                if item.text.strip()
            ]

            # Conditions
            try:
                btn_cond = driver.find_element(
                    By.CSS_SELECTOR, "button.expand-button.condition"
                )
                safe_click(driver, btn_cond)
                time.sleep(1)
            except:
                pass
            conditions = [
                item.text.strip()
                for item in driver.find_elements(
                    By.CSS_SELECTOR, ".remaining-items li span"
                )
                if item.text.strip()
            ]

            data["details"] = {
                "rating": rating,
                "reviews": reviews,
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
    output_file_path = os.path.join(output_folder, "WEBMD_Results.json")

    try:
        with open(input_file, 'r') as f:
            lines = f.readlines()

        total = len(lines)
        log(f"WebMD: Found {total} entries. Starting...")

        for i, line in enumerate(lines):
            if not line.strip():
                continue
            parts = line.strip().split('\t')

            # Expect: ID, Name, City, State, Specialty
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
                res['id'] = doc_id
                all_results.append(res)

                with open(output_file_path, 'w', encoding='utf-8') as f:
                    json.dump(all_results, f, indent=4)

                time.sleep(random.uniform(4, 7))
            else:
                log(f"WebMD: Skipping line {i+1} (bad format)")

        log("WebMD: JOB COMPLETE")
        return output_file_path

    except Exception as e:
        log(f"WebMD: Fatal Error: {e}")
        raise
    finally:
        try:
            driver.quit()
        except:
            pass


# ===============================
# MAIN UNIFIED TKINTER DESKTOP UI
# ===============================

class MultiScraperApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Multi-Site Doctor Scraper")
        self.root.geometry("900x750")

        header = tk.Label(
            root,
            text="Doctor Scraper (Sharecare + Vitals + WebMD)",
            font=("Segoe UI", 16, "bold"),
        )
        header.pack(pady=15)

        # Input file
        input_frame = tk.Frame(root)
        input_frame.pack(pady=5, padx=15, fill='x')
        tk.Label(
            input_frame,
            text="Input File (.txt):",
            width=15,
            anchor='w',
            font=("Segoe UI", 10),
        ).pack(side=tk.LEFT)
        self.entry_input = tk.Entry(input_frame)
        self.entry_input.pack(side=tk.LEFT, fill='x', expand=True, padx=5)
        tk.Button(input_frame, text="Browse", command=self.select_input).pack(side=tk.LEFT)

        # Output folder
        output_frame = tk.Frame(root)
        output_frame.pack(pady=5, padx=15, fill='x')
        tk.Label(
            output_frame,
            text="Output Folder:",
            width=15,
            anchor='w',
            font=("Segoe UI", 10),
        ).pack(side=tk.LEFT)
        self.entry_output = tk.Entry(output_frame)
        self.entry_output.pack(side=tk.LEFT, fill='x', expand=True, padx=5)
        tk.Button(output_frame, text="Browse", command=self.select_output).pack(side=tk.LEFT)

        # Site selection
        options_frame = tk.Frame(root)
        options_frame.pack(pady=10)

        self.chk_sharecare = BooleanVar(value=True)
        self.chk_vitals = BooleanVar(value=True)
        self.chk_webmd = BooleanVar(value=True)
        self.headless_var = BooleanVar(value=True)

        Checkbutton(
            options_frame,
            text="Sharecare",
            variable=self.chk_sharecare,
            font=("Segoe UI", 10),
        ).pack(side=tk.LEFT, padx=10)
        Checkbutton(
            options_frame,
            text="Vitals",
            variable=self.chk_vitals,
            font=("Segoe UI", 10),
        ).pack(side=tk.LEFT, padx=10)
        Checkbutton(
            options_frame,
            text="WebMD",
            variable=self.chk_webmd,
            font=("Segoe UI", 10),
        ).pack(side=tk.LEFT, padx=10)

        Checkbutton(
            options_frame,
            text="Headless Mode (Recommended)",
            variable=self.headless_var,
            font=("Segoe UI", 10),
        ).pack(side=tk.LEFT, padx=20)

        # Start button
        self.btn_start = tk.Button(
            root,
            text="START PROCESSING",
            bg="#28a745",
            fg="white",
            font=("Segoe UI", 11, "bold"),
            padx=20,
            pady=5,
            command=self.start_thread,
        )
        self.btn_start.pack(pady=10)

        # Log
        self.log_area = scrolledtext.ScrolledText(
            root,
            width=105,
            height=25,
            state='disabled',
            font=("Consolas", 9),
        )
        self.log_area.pack(pady=10, padx=15)

        self.is_running = False

    def log(self, msg):
        self.log_area.config(state='normal')
        self.log_area.insert(tk.END, f"[{time.strftime('%H:%M:%S')}] {msg}\n")
        self.log_area.see(tk.END)
        self.log_area.config(state='disabled')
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
            messagebox.showerror("Error", "Please select input file and output folder")
            return

        if not (
            self.chk_sharecare.get()
            or self.chk_vitals.get()
            or self.chk_webmd.get()
        ):
            messagebox.showwarning(
                "No selection", "Please select at least one website to scrape."
            )
            return

        self.is_running = True
        self.btn_start.config(state='disabled', text="Running...", bg="#6c757d")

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
                    path = run_sharecare(input_file, output_folder, headless, self.log)
                    results.append(f"Sharecare -> {path}")
                except Exception as e:
                    errors.append(f"Sharecare error: {e}")

            if self.chk_vitals.get():
                try:
                    path = run_vitals(input_file, output_folder, headless, self.log)
                    results.append(f"Vitals -> {path}")
                except Exception as e:
                    errors.append(f"Vitals error: {e}")

            if self.chk_webmd.get():
                try:
                    path = run_webmd(input_file, output_folder, headless, self.log)
                    results.append(f"WebMD -> {path}")
                except Exception as e:
                    errors.append(f"WebMD error: {e}")

        finally:
            def finish():
                self.is_running = False
                self.btn_start.config(
                    state='normal',
                    text="START PROCESSING",
                    bg="#28a745",
                )
                if results:
                    messagebox.showinfo(
                        "Done",
                        "Scraping completed:\n\n" + "\n".join(results),
                    )
                if errors:
                    messagebox.showwarning(
                        "Some Errors",
                        "The following errors occurred:\n\n" + "\n".join(errors),
                    )

            self.root.after(0, finish)


if __name__ == "__main__":
    root = tk.Tk()
    app = MultiScraperApp(root)
    root.mainloop()
