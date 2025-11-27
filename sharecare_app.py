import tkinter as tk
from tkinter import filedialog, scrolledtext, messagebox, Checkbutton, BooleanVar
import threading
import json
import time
import os
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from webdriver_manager.chrome import ChromeDriverManager

class SharecareDesktopApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Sharecare Professional Scraper")
        self.root.geometry("850x700")

        # --- UI ELEMENTS ---
        header = tk.Label(root, text="Sharecare Batch Scraper (Optimized)", font=("Segoe UI", 16, "bold"))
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

        # Options Section
        options_frame = tk.Frame(root)
        options_frame.pack(pady=10)
        
        self.headless_var = BooleanVar(value=True)
        chk_headless = Checkbutton(options_frame, text="Headless Mode (Faster/Invisible)", 
                                   variable=self.headless_var, font=("Segoe UI", 10))
        chk_headless.pack(side=tk.LEFT, padx=10)

        # Start Button
        self.btn_start = tk.Button(root, text="START PROCESSING", bg="#28a745", fg="white", 
                                   font=("Segoe UI", 11, "bold"), padx=20, pady=5, command=self.start_thread)
        self.btn_start.pack(pady=10)

        # Logging Area
        self.log_area = scrolledtext.ScrolledText(root, width=95, height=22, state='disabled', font=("Consolas", 9))
        self.log_area.pack(pady=10, padx=15)

        # Internal State
        self.is_running = False

    def log(self, msg):
        """Updates the log window in the GUI thread safe"""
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

            self.is_running = True
            self.btn_start.config(state='disabled', text="Running...", bg="#6c757d")
            threading.Thread(target=self.run_process, args=(input_file, output_folder), daemon=True).start()

    # --- OPTIMIZED SELENIUM LOGIC ---

    def safe_click(self, driver, element):
        """Forces a click using JS if standard click fails"""
        try:
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
            time.sleep(0.2)
            element.click()
        except Exception:
            driver.execute_script("arguments[0].click();", element)

    def scrape_doctor(self, driver, doctor_name, city, state):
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
                btn = WebDriverWait(driver, 1).until(EC.element_to_be_clickable((By.ID, "onetrust-accept-btn-handler")))
                btn.click()
            except: pass

            # Step 2: Search
            try:
                name_input = WebDriverWait(driver, 10).until(EC.visibility_of_element_located((By.ID, "what")))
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
                self.log("Search timed out.")
                return data

            # Check for "0 results"
            page_source = driver.page_source.lower()
            if "0 result" in page_source or "no results" in page_source:
                self.log("Sharecare reported 0 results.")
                data["status"] = "Not Found (0 Results)"
                return data

            # Step 3: Click FIRST Profile
            try:
                cards = driver.find_elements(By.CSS_SELECTOR, ".ProviderCard, .ProviderCardAlternative")
                if cards:
                    first_card = cards[0]
                    # Logic: Find clickable elements (Link or Header)
                    try:
                        link = first_card.find_element(By.TAG_NAME, "a")
                        self.safe_click(driver, link)
                    except:
                        self.safe_click(driver, first_card)
                    
                    # Wait for profile load
                    WebDriverWait(driver, 8).until(EC.presence_of_element_located((By.CLASS_NAME, "ProviderLeadStyleTwo-meta")))
                else:
                    self.log("No result cards found.")
                    data["status"] = "Not Found"
                    return data
            except Exception as e:
                self.log(f"Error clicking profile: {str(e)[:50]}")
                return data

            # Step 4: Extract Basic Data
            profile_details = {}
            try:
                # Optimized extraction using get_attribute for hidden text support
                try:
                    rating = driver.find_element(By.XPATH, "//div[contains(@class, 'ProviderLeadStyleTwo-count')]").get_attribute("textContent").strip().split()[0]
                except: rating = "N/A"

                try:
                    meta = driver.find_element(By.CLASS_NAME, "ProviderLeadStyleTwo-meta").text.strip()
                    if "Age" in meta:
                        parts = meta.split(' Age ')
                        specialty = parts[0].strip()
                        age = f"Age {parts[1].strip()}" if len(parts) > 1 else "Unknown"
                    else:
                        specialty = meta; age = "Unknown"
                except: specialty = "Unknown"; age = "Unknown"

                try:
                    years_exp = driver.find_element(By.CLASS_NAME, "ProviderLeadStyleTwo-experience").text.strip()
                except: years_exp = "N/A"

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
                # Expand List
                search_input = WebDriverWait(driver, 5).until(EC.presence_of_element_located((By.ID, "experience-search")))
                self.safe_click(driver, search_input)
                time.sleep(1.5) # Animation wait

                # Get all cards
                cards = driver.find_elements(By.CLASS_NAME, "ProviderExperienceModule-card")
                
                for card in cards:
                    try:
                        title = card.find_element(By.CLASS_NAME, "ProviderExperienceModule-card-title").text.strip()
                        
                        # Pseudo-element extraction
                        freq_div = card.find_element(By.CLASS_NAME, "ProviderExperienceModule-card-frequency")
                        target_span = freq_div.find_element(By.TAG_NAME, "span")

                        script = "return window.getComputedStyle(arguments[0], '::before').getPropertyValue('content');"
                        raw_content = driver.execute_script(script, target_span)

                        frequency = raw_content.strip('"') if (raw_content and raw_content != "none") else f"Level {freq_div.get_attribute('data-level')}"

                        conditions_list.append({"condition_procedure": title, "treatment_frequency": frequency})
                    except: continue
            except Exception:
                pass

            profile_details["procedures_and_conditions"] = conditions_list
            data["details"] = profile_details
            data["status"] = "Success"
            self.log(f"Successfully scraped: {doctor_name}")
            return data

        except Exception as e:
            self.log(f"Critical error: {str(e)[:50]}")
            return data

    def run_process(self, input_file, output_folder):
        self.log("Initializing Optimized Browser...")
        
        # --- PRO OPTIMIZATIONS ---
        options = webdriver.ChromeOptions()
        
        # 1. Image Blocking (Huge Speed Boost)
        prefs = {"profile.managed_default_content_settings.images": 2}
        options.add_experimental_option("prefs", prefs)
        
        # 2. Anti-Detection Flags
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option('useAutomationExtension', False)
        
        # 3. Headless Toggle
        if self.headless_var.get():
            options.add_argument("--headless=new")
            options.add_argument("--window-size=1920,1080")
        else:
            options.add_argument("--start-maximized")

        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=options)

        all_results = []
        output_file_path = os.path.join(output_folder, "SHARECARE_Results.json")

        try:
            with open(input_file, 'r') as f:
                lines = f.readlines()

            total = len(lines)
            self.log(f"Found {total} entries. Starting...")

            for i, line in enumerate(lines):
                if not line.strip(): continue
                parts = line.strip().split('\t')
                
                if len(parts) >= 4:
                    doc_number = parts[0]
                    doc_name = parts[1]
                    doc_city = parts[2]
                    doc_state = parts[3]
                    
                    self.log(f"[{i+1}/{total}] Processing: {doc_name}")
                    result = self.scrape_doctor(driver, doc_name, doc_city, doc_state)
                    result['doctor_number'] = doc_number 
                    all_results.append(result)

                    # Incremental Save
                    with open(output_file_path, 'w', encoding='utf-8') as json_file:
                        json.dump(all_results, json_file, indent=4, ensure_ascii=False)
                else:
                    self.log(f"Skipping line {i+1}: Bad format")

            self.log("--- JOB COMPLETE ---")
            messagebox.showinfo("Success", f"Done! Data saved to {output_file_path}")

        except Exception as e:
            self.log(f"Fatal Error: {e}")
            messagebox.showerror("Error", str(e))
        finally:
            driver.quit()
            self.is_running = False
            self.btn_start.config(state='normal', text="START PROCESSING", bg="#28a745")

if __name__ == "__main__":
    root = tk.Tk()
    app = SharecareDesktopApp(root)
    root.mainloop()