import tkinter as tk
from tkinter import filedialog, scrolledtext, messagebox
import threading
import json
import time
import random
import os
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException, ElementClickInterceptedException, ElementNotInteractableException
from webdriver_manager.chrome import ChromeDriverManager

class SharecareDesktopApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Sharecare Doctor Scraper v4.0 (Results Fix)")
        self.root.geometry("800x650")

        # --- UI ELEMENTS ---
        tk.Label(root, text="Sharecare Batch Scraper", font=("Arial", 16, "bold")).pack(pady=10)

        # Input File Section
        input_frame = tk.Frame(root)
        input_frame.pack(pady=5, padx=10, fill='x')
        tk.Label(input_frame, text="Input File (.txt):", width=15, anchor='w').pack(side=tk.LEFT)
        self.entry_input = tk.Entry(input_frame)
        self.entry_input.pack(side=tk.LEFT, fill='x', expand=True, padx=5)
        tk.Button(input_frame, text="Browse", command=self.select_input).pack(side=tk.LEFT)

        # Output Folder Section
        output_frame = tk.Frame(root)
        output_frame.pack(pady=5, padx=10, fill='x')
        tk.Label(output_frame, text="Output Folder:", width=15, anchor='w').pack(side=tk.LEFT)
        self.entry_output = tk.Entry(output_frame)
        self.entry_output.pack(side=tk.LEFT, fill='x', expand=True, padx=5)
        tk.Button(output_frame, text="Browse", command=self.select_output).pack(side=tk.LEFT)

        # Start Button
        self.btn_start = tk.Button(root, text="START PROCESSING", bg="green", fg="white", font=("Arial", 12, "bold"), command=self.start_thread)
        self.btn_start.pack(pady=15)

        # Logging Area
        self.log_area = scrolledtext.ScrolledText(root, width=90, height=20, state='disabled')
        self.log_area.pack(pady=10, padx=10)

        # Internal State
        self.is_running = False

    def log(self, msg):
        """Updates the log window in the GUI thread safe"""
        self.log_area.config(state='normal')
        self.log_area.insert(tk.END, msg + "\n")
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
        if not self.is_running:
            input_file = self.entry_input.get()
            output_folder = self.entry_output.get()

            if not input_file or not output_folder:
                messagebox.showerror("Error", "Please select input file and output folder")
                return

            self.is_running = True
            self.btn_start.config(state='disabled', text="Running...")
            threading.Thread(target=self.run_process, args=(input_file, output_folder), daemon=True).start()

    # --- SELENIUM LOGIC ---

    def safe_click(self, driver, element):
        """Forces a click even if element is obscured"""
        try:
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
            time.sleep(0.5)
            element.click()
        except Exception:
            driver.execute_script("arguments[0].click();", element)

    def handle_cookie_consent(self, driver):
        try:
            accept_button = WebDriverWait(driver, 3).until(
                EC.element_to_be_clickable((By.ID, "onetrust-accept-btn-handler"))
            )
            accept_button.click()
            self.log("Cookie consent accepted.")
        except Exception:
            pass

    def scrape_doctor(self, driver, doctor_name, city, state):
        data = {
            "doctor_name": doctor_name,
            "status": "Failed",
            "details": {}
        }

        try:
            # Step 1: Open Sharecare
            driver.get("https://providers.sharecare.com/find-a-doctor")
            self.handle_cookie_consent(driver)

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
                time.sleep(1.5) 
                
                location_input.send_keys(Keys.RETURN)
                self.log(f"Searching for: {doctor_name}...")
                
                # FIX: Wait for ANY type of result card (Standard OR Alternative)
                # The CSS selector checks for both classes
                WebDriverWait(driver, 10).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, ".ProviderCard, .ProviderCardAlternative"))
                )
                
            except TimeoutException:
                # Double check if maybe "ProviderResultsPage-title" loaded (means 0 results or list loaded)
                if len(driver.find_elements(By.CLASS_NAME, "ProviderResultsPage-title")) > 0:
                    pass # Results page loaded, proceed to click logic
                else:
                    self.log("Error: Search timed out (No results found).")
                    return data

            time.sleep(2)

            # Step 3: Click FIRST Profile
            # The name input "Aasia S Romano" vs HTML "Dr. Aasia Romano, MD" often causes mismatches.
            # Since we searched specific City/State, the first result is 99% correct.
            try:
                # Find all result cards (supporting both layouts)
                cards = driver.find_elements(By.CSS_SELECTOR, ".ProviderCard, .ProviderCardAlternative")
                
                if len(cards) > 0:
                    first_card = cards[0]
                    # We need to find the clickable link inside the card
                    # Usually it's an <a> tag with class header or just the h3
                    try:
                        link = first_card.find_element(By.CSS_SELECTOR, "a[href*='/doctor/']")
                        self.safe_click(driver, link)
                    except:
                        # Fallback: click the H3
                        h3 = first_card.find_element(By.TAG_NAME, "h3")
                        self.safe_click(driver, h3)
                        
                    self.log("Clicked first result.")
                else:
                    self.log("No provider cards found in results.")
                    data["status"] = "Not Found"
                    return data

            except Exception as e:
                self.log(f"Error clicking profile: {e}")
                return data

            # Step 4: Extract Basic Data
            profile_details = {}
            try:
                WebDriverWait(driver, 10).until(
                    EC.presence_of_element_located((By.CLASS_NAME, "ProviderLeadStyleTwo-meta"))
                )
                
                # Rating
                try:
                    rating_el = driver.find_element(By.XPATH, "//div[contains(@class, 'ProviderLeadStyleTwo-count')]")
                    rating_text = rating_el.get_attribute("textContent").strip()
                    rating = rating_text.split()[0] if rating_text else "N/A"
                except: rating = "N/A"

                # Meta (Age/Specialty)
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
                    specialty = "Unknown"; age = "Unknown"

                # Experience
                try:
                    exp_el = driver.find_element(By.CLASS_NAME, "ProviderLeadStyleTwo-experience")
                    years_exp = exp_el.text.strip()
                except: years_exp = "N/A"

                profile_details = {
                    "rating": rating,
                    "age": age,
                    "specialty": specialty,
                    "years_experience": years_exp
                }

            except Exception as e:
                self.log(f"Error parsing basic data: {e}")

            # Step 5: Extract Conditions
            conditions_list = []
            try:
                # Click search bar to expand
                search_input = WebDriverWait(driver, 10).until(
                    EC.presence_of_element_located((By.ID, "experience-search"))
                )
                self.safe_click(driver, search_input)
                time.sleep(2)

                cards = driver.find_elements(By.CLASS_NAME, "ProviderExperienceModule-card")
                
                for card in cards:
                    try:
                        title = card.find_element(By.CLASS_NAME, "ProviderExperienceModule-card-title").text.strip()
                        
                        freq_div = card.find_element(By.CLASS_NAME, "ProviderExperienceModule-card-frequency")
                        target_span = freq_div.find_element(By.TAG_NAME, "span")

                        script = "return window.getComputedStyle(arguments[0], '::before').getPropertyValue('content');"
                        raw_content = driver.execute_script(script, target_span)

                        if raw_content and raw_content != "none":
                            frequency = raw_content.strip('"') 
                        else:
                            level = freq_div.get_attribute("data-level")
                            frequency = f"Level {level}"

                        conditions_list.append({
                            "condition_procedure": title,
                            "treatment_frequency": frequency
                        })
                    except: continue

            except Exception as e:
                self.log(f"Conditions extraction warning: {e}")

            profile_details["procedures_and_conditions"] = conditions_list
            data["details"] = profile_details
            data["status"] = "Success"
            self.log(f"Success: {doctor_name}")
            return data

        except Exception as e:
            self.log(f"Critical error for {doctor_name}: {e}")
            return data

    def run_process(self, input_file, output_folder):
        self.log("Starting Browser...")
        
        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service)
        driver.maximize_window()

        all_results = []
        output_file_path = os.path.join(output_folder, "SHARECARE_Results.json")

        try:
            with open(input_file, 'r') as f:
                lines = f.readlines()

            total = len(lines)
            self.log(f"Found {total} entries. Starting loop...")

            for i, line in enumerate(lines):
                if not line.strip(): continue
                
                parts = line.strip().split('\t')
                
                if len(parts) >= 4:
                    doc_number = parts[0]
                    doc_name = parts[1]
                    doc_city = parts[2]
                    doc_state = parts[3]
                    
                    self.log(f"Processing [{i+1}/{total}]: {doc_name}")
                    
                    result = self.scrape_doctor(driver, doc_name, doc_city, doc_state)
                    result['doctor_number'] = doc_number 
                    all_results.append(result)

                    with open(output_file_path, 'w', encoding='utf-8') as json_file:
                        json.dump(all_results, json_file, indent=4, ensure_ascii=False)
                else:
                    self.log(f"Skipping line {i+1}: Insufficient data columns")

            self.log("--- PROCESSING COMPLETE ---")
            messagebox.showinfo("Success", f"Done! Data saved to {output_file_path}")

        except Exception as e:
            self.log(f"Global Error: {e}")
            messagebox.showerror("Error", str(e))
        finally:
            driver.quit()
            self.is_running = False
            self.btn_start.config(state='normal', text="START PROCESSING")

if __name__ == "__main__":
    root = tk.Tk()
    app = SharecareDesktopApp(root)
    root.mainloop()