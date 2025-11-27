from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException
import time
import random
import json

def handle_cookie_consent(driver):
    try:
        accept_button = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.ID, "onetrust-accept-btn-handler"))
        )
        accept_button.click()
        print("Cookie consent accepted.")
    except TimeoutException:
        print("Cookie banner did not appear or took too long.")
    except Exception as e:
        print(f"Error accepting cookie consent: {e}")

def extract_sharecare_data(doctor_name, city, state):
    driver = webdriver.Chrome() 

    try:
        # Step 1: Open Sharecare
        driver.get("https://providers.sharecare.com/find-a-doctor")
        print("Opened Sharecare Find a Doctor page")
        handle_cookie_consent(driver)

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
            time.sleep(1) 
            location_input.send_keys(Keys.RETURN)
            print(f"Search for doctor: {doctor_name} in {city}, {state}")
        except TimeoutException:
            return {"status": "ERROR", "message": "Search inputs not found"}

        time.sleep(random.randint(3, 5))

        # Step 3: Click Profile
        try:
            doctor_name_element = WebDriverWait(driver, 10).until(
                EC.element_to_be_clickable((By.XPATH, f"//h3[contains(text(), '{doctor_name}')]"))
            )
            doctor_name_element.click()
            print(f"Clicked on doctor profile for: {doctor_name}")
        except TimeoutException:
            return {"status": "DOCTOR NOT FOUND"}

        # Step 4: Extract Basic Data
        profile_data = {}
        try:
            WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.CLASS_NAME, "ProviderLeadStyleTwo-meta"))
            )
            
            # --- Rating ---
            try:
                rating_el = driver.find_element(By.XPATH, "//div[contains(@class, 'ProviderLeadStyleTwo-count')]")
                rating_text = rating_el.get_attribute("textContent").strip()
                rating = rating_text.split()[0] if rating_text else "N/A"
            except: rating = "N/A"

            # --- Meta Data ---
            try:
                meta = driver.find_element(By.CLASS_NAME, "ProviderLeadStyleTwo-meta").text.strip()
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

            # --- Experience Years ---
            try:
                exp_el = driver.find_element(By.CLASS_NAME, "ProviderLeadStyleTwo-experience")
                years_exp = exp_el.text.strip()
            except: years_exp = "N/A"

            profile_data = {
                "doctor_name": doctor_name,
                "rating": rating,
                "age": age,
                "specialty": specialty,
                "years_experience": years_exp
            }

        except Exception as e:
            print(f"Error parsing basic data: {e}")

        # --- STEP 5: EXTRACT CONDITIONS (Using JS for Pseudo-Elements) ---
        conditions_list = []
        try:
            # Click the search bar to reveal items
            search_input = WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.ID, "experience-search"))
            )
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", search_input)
            time.sleep(1)
            search_input.click()
            print("Expanded conditions list.")
            time.sleep(2)

            container = driver.find_element(By.ID, "condition-items")
            cards = container.find_elements(By.CLASS_NAME, "ProviderExperienceModule-card")
            
            print(f"Found {len(cards)} entries. Extracting details...")

            for card in cards:
                try:
                    # 1. Get Title
                    title = card.find_element(By.CLASS_NAME, "ProviderExperienceModule-card-title").text.strip()

                    # 2. Get Frequency via Pseudo-element
                    # Locate the container of the frequency
                    freq_div = card.find_element(By.CLASS_NAME, "ProviderExperienceModule-card-frequency")
                    # Locate the SPAN inside it (as per your CSS logic)
                    target_span = freq_div.find_element(By.TAG_NAME, "span")

                    # JavaScript to get 'content' of ::before
                    # This retrieves the CSS value, e.g., '"May Perform"' (with quotes)
                    script = "return window.getComputedStyle(arguments[0], '::before').getPropertyValue('content');"
                    raw_content = driver.execute_script(script, target_span)

                    # 3. Clean the text
                    # If CSS returns "none" or empty, fallback to data-level
                    if raw_content and raw_content != "none":
                        # .strip('"') removes the CSS quotes surrounding the text
                        frequency = raw_content.strip('"') 
                    else:
                        # Fallback if CSS loading fails
                        level = freq_div.get_attribute("data-level")
                        frequency = f"Level {level}"

                    conditions_list.append({
                        "condition_procedure": title,
                        "treatment_frequency": frequency
                    })

                except Exception as loop_err:
                    continue

        except Exception as e:
            print(f"Error extracting conditions: {e}")

        profile_data["procedures_and_conditions"] = conditions_list
        return profile_data

    finally:
        driver.quit()

# Run Script
doctor_name = "Dr. Adeline Boatin"
city = "Boston"
state = "MA"
data = extract_sharecare_data(doctor_name, city, state)

# Output
print(json.dumps(data, indent=4, ensure_ascii=False))

with open(f"{doctor_name.replace(' ', '_')}_sharecare.json", "w", encoding='utf-8') as f:
    json.dump(data, f, indent=4, ensure_ascii=False)