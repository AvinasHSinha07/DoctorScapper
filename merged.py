# --- PYTHON 3.13 COMPATIBILITY PATCH ---
import sys
try:
    import setuptools
except ImportError:
    pass
# ---------------------------------------

import tkinter as tk
from tkinter import filedialog, scrolledtext, messagebox, Checkbutton, BooleanVar
import threading
import json
import time
import random
import os
import re

# --- IMPORTS FOR VITALS (Anti-Detect) ---
import undetected_chromedriver as uc

# --- IMPORTS FOR SHARECARE (Standard Selenium) ---
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager

# --- SHARED SELENIUM IMPORTS ---
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException

class UnifiedDoctorScraperApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Unified Doctor Scraper (Vitals & Sharecare)")
        self.root.geometry("900x800")

        # --- UI ELEMENTS ---
        header = tk.Label(root, text="Multi-Site Doctor Scraper", font=("Segoe UI", 16, "bold"))
        header.pack(pady=15)

        # Input File Section
        input_frame = tk.Frame(root)
        input_frame.pack(pady=5, padx=15, fill='x')
        tk.Label(input_frame, text="Input File (.txt):", width=15, anchor='w', font=("Segoe UI", 10)).pack(side=tk.LEFT)
        self.entry_input = tk.Entry(input_frame)
        self.entry_input.pack(side=tk.LEFT, fill='x', expand=True, padx=5)
        tk.Button(input_frame, text="Browse", command=self.select_input).pack(side=tk.LEFT)

        # Output Folder Section
        output_frame = tk.Frame(root)
        output_frame.pack(pady=5, padx=15, fill='x')
        tk.Label(output_frame, text="Output Folder:", width=15, anchor='w', font=("Segoe UI", 10)).pack(side=tk.LEFT)
        self.entry_output = tk.Entry(output_frame)
        self.entry_output.pack(side=tk.LEFT, fill='x', expand=True, padx=5)
        tk.Button(output_frame, text="Browse", command=self.select_output).pack(side=tk.LEFT)

        # --- OPTIONS SECTION ---
        options_frame = tk.LabelFrame(root, text="Target Websites & Settings", font=("Segoe UI", 10, "bold"))
        options_frame.pack(pady=10, padx=15, fill="x")

        # Website Checkboxes
        self.var_vitals = BooleanVar(value=True)
        self.var_sharecare = BooleanVar(value=True)
        
        chk_vitals = Checkbutton(options_frame, text="Scrape Vitals.com", variable=self.var_vitals, font=("Segoe UI", 10))
        chk_vitals.pack(side=tk.LEFT, padx=20, pady=10)
        
        chk_sharecare = Checkbutton(options_frame, text="Scrape Sharecare.com", variable=self.var_sharecare, font=("Segoe UI", 10))
        chk_sharecare.pack(side=tk.LEFT, padx=20, pady=10)

        # Headless Option
        tk.Frame(options_frame, width=20).pack(side=tk.LEFT) # Spacer
        self.headless_var = BooleanVar(value=True)
        chk_headless = Checkbutton(options_frame, text="Headless Mode (Background)", variable=self.headless_var, font=("Segoe UI", 10))
        chk_headless.pack(side=tk.LEFT, padx=20, pady=10)

        # Start Button
        self.btn_start = tk.Button(root, text="START PROCESSING", bg="#007bff", fg="white", 
                                   font=("Segoe UI", 11, "bold"), padx=20, pady=5, command=self.start_thread)
        self.btn_start.pack(pady=10)

        # Logging Area
        self.log_area = scrolledtext.ScrolledText(root, width=100, height=25, state='disabled', font=("Consolas", 9))
        self.log_area.pack(pady=10, padx=15)

        # Internal State
        self.is_running = False

    # --- UI HELPERS ---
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
        if not self.is_running:
            input_file = self.entry_input.get()
            output_folder = self.entry_output.get()

            if not input_file or not output_folder:
                messagebox.showerror("Error", "Please select input file and output folder")
                return

            if not self.var_vitals.get() and not self.var_sharecare.get():
                messagebox.showerror("Error", "Please select at least one website to scrape.")
                return

            self.is_running = True
            self.btn_start.config(state='disabled', text="Running...", bg="#6c757d")
            threading.Thread(target=self.run_batch_process, args=(input_file, output_folder), daemon=True).start()

    # =========================================================================
    # MASTER PROCESS CONTROLLER
    # =========================================================================
    def run_batch_process(self, input_file, output_folder):
        # 1. Read Data
        try:
            with open(input_file, 'r') as f:
                raw_lines = f.readlines()
            
            # Parse doctors once
            doctors = []
            for line in raw_lines:
                if line.strip():
                    parts = line.strip().split('\t')
                    if len(parts) >= 4:
                        doctors.append({
                            "id": parts[0],
                            "name": parts[1],
                            "city": parts[2],
                            "state": parts[3]
                        })
            
            self.log(f"Loaded {len(doctors)} doctors from file.")
        except Exception as e:
            self.log(f"Error reading file: {e}")
            self.reset_ui()
            return

        # 2. Run Vitals (If Checked)
        if self.var_vitals.get():
            self.log("--- STARTING VITALS.COM ---")
            self.process_vitals(doctors, output_folder)
            self.log("--- VITALS COMPLETED ---")
            time.sleep(2) # Cooldown between browsers

        # 3. Run Sharecare (If Checked)
        if self.var_sharecare.get():
            self.log("--- STARTING SHARECARE.COM ---")
            self.process_sharecare(doctors, output_folder)
            self.log("--- SHARECARE COMPLETED ---")

        self.log("ALL JOBS FINISHED.")
        messagebox.showinfo("Success", "All selected scrapers have finished.")
        self.reset_ui()

    def reset_ui(self):
        self.is_running = False
        self.btn_start.config(state='normal', text="START PROCESSING", bg="#007bff")

    # =========================================================================
    # SHARECARE LOGIC (Standard Selenium)
    # =========================================================================
    def process_sharecare(self, doctors, output_folder):
        options = webdriver.ChromeOptions()
        prefs = {"profile.managed_default_content_settings.images": 2}
        options.add_experimental_option("prefs", prefs)
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option('useAutomationExtension', False)
        
        if self.headless_var.get():
            options.add_argument("--headless=new")
        
        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=options)
        
        results = []
        save_path = os.path.join(output_folder, "SHARECARE_Results.json")
        total = len(doctors)

        try:
            for i, doc in enumerate(doctors):
                if not self.is_running: break
                self.log(f"[Sharecare] {i+1}/{total}: {doc['name']}")
                
                try:
                    data = self.scrape_sharecare_single(driver, doc)
                    data['doctor_number'] = doc['id']
                    results.append(data)

                    # Incremental Save
                    with open(save_path, 'w', encoding='utf-8') as f:
                        json.dump(results, f, indent=4, ensure_ascii=False)
                except Exception as e:
                    self.log(f"[Sharecare] Error on {doc['name']}: {str(e)[:50]}")

        finally:
            driver.quit()

    def scrape_sharecare_single(self, driver, doc):
        data = {"doctor_name": doc['name'], "status": "Failed", "details": {}}
        
        try:
            driver.get("https://providers.sharecare.com/find-a-doctor")
            
            # Cookie
            try:
                btn = WebDriverWait(driver, 1).until(EC.element_to_be_clickable((By.ID, "onetrust-accept-btn-handler")))
                btn.click()
            except: pass

            # Search
            try:
                name_input = WebDriverWait(driver, 8).until(EC.visibility_of_element_located((By.ID, "what")))
                name_input.clear()
                name_input.send_keys(doc['name'])
                
                loc_input = driver.find_element(By.ID, "where")
                loc_input.clear()
                loc_input.send_keys(f"{doc['city']}, {doc['state']}")
                time.sleep(1)
                loc_input.send_keys(Keys.RETURN)
                
                WebDriverWait(driver, 8).until(
                    lambda d: d.find_elements(By.CSS_SELECTOR, ".ProviderCard, .ProviderCardAlternative") or 
                              "0 result" in d.page_source.lower()
                )
            except: 
                return data

            if "0 result" in driver.page_source.lower():
                data["status"] = "Not Found"
                return data

            # Click Profile
            try:
                cards = driver.find_elements(By.CSS_SELECTOR, ".ProviderCard, .ProviderCardAlternative")
                if cards:
                    first = cards[0]
                    try: first.find_element(By.TAG_NAME, "a").click()
                    except: driver.execute_script("arguments[0].click();", first)
                    
                    WebDriverWait(driver, 8).until(EC.presence_of_element_located((By.CLASS_NAME, "ProviderLeadStyleTwo-meta")))
                else:
                    return data
            except: return data

            # Extract Info
            details = {}
            try:
                details['rating'] = driver.find_element(By.XPATH, "//div[contains(@class, 'ProviderLeadStyleTwo-count')]").get_attribute("textContent").strip().split()[0]
            except: details['rating'] = "N/A"
            
            # Conditions
            conditions = []
            try:
                # Expand
                try: 
                    driver.find_element(By.ID, "experience-search").click()
                    time.sleep(1)
                except: pass

                cards = driver.find_elements(By.CLASS_NAME, "ProviderExperienceModule-card")
                for c in cards:
                    try:
                        title = c.find_element(By.CLASS_NAME, "ProviderExperienceModule-card-title").text.strip()
                        freq_div = c.find_element(By.CLASS_NAME, "ProviderExperienceModule-card-frequency")
                        target_span = freq_div.find_element(By.TAG_NAME, "span")
                        script = "return window.getComputedStyle(arguments[0], '::before').getPropertyValue('content');"
                        raw_cont = driver.execute_script(script, target_span)
                        freq = raw_cont.strip('"') if (raw_cont and raw_cont != "none") else f"Level {freq_div.get_attribute('data-level')}"
                        conditions.append({"condition": title, "frequency": freq})
                    except: continue
            except: pass
            
            details['conditions'] = conditions
            data['details'] = details
            data['status'] = "Success"

        except Exception:
            pass
        
        return data

    # =========================================================================
    # VITALS LOGIC (Undetected Chromedriver)
    # =========================================================================
    def process_vitals(self, doctors, output_folder):
        options = uc.ChromeOptions()
        prefs = {"profile.managed_default_content_settings.images": 2}
        options.add_experimental_option("prefs", prefs)
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-gpu")
        
        if self.headless_var.get():
            options.add_argument("--headless=new")
        
        try:
            driver = uc.Chrome(options=options)
        except Exception as e:
            self.log(f"Failed to start Vitals Driver: {e}")
            return

        results = []
        save_path = os.path.join(output_folder, "VITALS_Results.json")
        total = len(doctors)

        try:
            for i, doc in enumerate(doctors):
                if not self.is_running: break
                self.log(f"[Vitals] {i+1}/{total}: {doc['name']}")
                
                data = self.scrape_vitals_single(driver, doc)
                data['doctor_number'] = doc['id']
                results.append(data)

                with open(save_path, 'w', encoding='utf-8') as f:
                    json.dump(results, f, indent=4)
                
                time.sleep(random.uniform(3, 5)) # Safety delay

        finally:
            try: driver.quit()
            except: pass

    def scrape_vitals_single(self, driver, doc):
        data = {"doctor_name": doc['name'], "status": "Failed", "details": {}}
        lastname = doc['name'].split()[-1].lower()

        try:
            driver.get("https://www.vitals.com")
            self.vitals_clean_ui(driver)
            
            # Check Cloudflare
            if "blocked" in driver.title.lower():
                self.log("Cloudflare Blocked. Pausing 30s...")
                time.sleep(30)

            # Search
            search_ok = False
            try:
                # Try finding inputs
                inputs = driver.find_elements(By.XPATH, "//input[@type='text']")
                name_in = None
                for inp in inputs:
                    if "specialty" in inp.get_attribute("placeholder").lower() or "condition" in inp.get_attribute("placeholder").lower():
                        name_in = inp
                        break
                
                if name_in:
                    name_in.send_keys(Keys.CONTROL + "a")
                    name_in.send_keys(Keys.DELETE)
                    for char in doc['name']:
                        name_in.send_keys(char)
                        time.sleep(0.05)
                    
                    # Try location
                    try:
                        loc_in = driver.find_element(By.XPATH, "//input[contains(@placeholder, 'Location')]")
                        loc_in.send_keys(Keys.CONTROL + "a")
                        loc_in.send_keys(Keys.DELETE)
                        loc_in.send_keys(f"{doc['city']}, {doc['state']}")
                        time.sleep(1)
                        loc_in.send_keys(Keys.RETURN)
                        search_ok = True
                    except:
                        name_in.send_keys(Keys.RETURN)
                        search_ok = True
            except: pass

            # Fallback URL
            if not search_ok:
                q_name = doc['name'].replace(" ", "+")
                q_loc = f"{doc['city']} {doc['state']}".replace(" ", "+")
                driver.get(f"https://www.vitals.com/search?q={q_name}&location={q_loc}")

            # Find Result
            found = False
            try:
                WebDriverWait(driver, 10).until(
                    lambda d: d.find_elements(By.CLASS_NAME, "provider-card") or "0 results" in d.page_source.lower()
                )
                
                cards = driver.find_elements(By.CLASS_NAME, "provider-card")
                for card in cards:
                    if lastname in card.text.lower():
                        link = card.find_element(By.TAG_NAME, "a")
                        driver.execute_script("arguments[0].click();", link)
                        found = True
                        break
            except: pass

            if not found:
                data['status'] = "Not Found"
                return data

            # Scrape Details
            WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.CLASS_NAME, "quickfacts-card")))
            self.vitals_clean_ui(driver)

            details = {}
            try: details['rating'] = driver.find_element(By.CSS_SELECTOR, ".quickfacts-card .rating-value").text.strip()
            except: details['rating'] = "N/A"

            try: 
                txt = driver.find_element(By.CSS_SELECTOR, ".quickfacts-card .rating-links").text
                details['reviews'] = re.findall(r'\d+', txt)[0]
            except: details['reviews'] = "0"

            try:
                icon = driver.find_element(By.CSS_SELECTOR, ".icons-calendar-o")
                details['years_experience'] = "".join(filter(str.isdigit, icon.find_element(By.XPATH, "./..").text))
            except: details['years_experience'] = "N/A"

            data['details'] = details
            data['status'] = "Success"

        except Exception as e:
            # self.log(f"Vitals Error: {e}") 
            pass
        
        return data

    def vitals_clean_ui(self, driver):
        try:
            # Cookies
            driver.execute_script("arguments[0].click();", driver.find_element(By.ID, "onetrust-accept-btn-handler"))
        except: pass
        try:
            # Popups
            driver.execute_script("arguments[0].click();", driver.find_element(By.CSS_SELECTOR, ".modal-close"))
        except: pass

if __name__ == "__main__":
    # Fix for multiprocessing with pyinstaller or complex threads
    from multiprocessing import freeze_support
    freeze_support()
    
    root = tk.Tk()
    app = UnifiedDoctorScraperApp(root)
    root.mainloop()