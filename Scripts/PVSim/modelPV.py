# %%
import pvlib
import matplotlib.pyplot as plt
import pandas as pd 

# %% [markdown]
# ### USER-CONFIGURABLE VARIABLES

# %%
surface_tilt=36             # module tilt angle [deg]
pitch=3.82                  # distance between rows [m]
pvrow_height=1              # height of panels [m]
albedo=0.15                 # ground albedo [-]
        
START_DATE = "2026/05/01 00:00"   # simulation start (inclusive)
END_DATE = "2026/11/14 23:59"     # simulation end (inclusive)
data_file_path = "dataset.csv"          # path to measured weather file (set via --weather)
temperature_model = "sapm"   # "module" use measured module temperature, "sapm" estimate cell temperature from ambient temperature, wind speed and absorbed POA irradiance
output_csv = f"pvSim_tilt{surface_tilt:.0f}_distance{pitch*100:.0f}_height{pvrow_height*100:.0f}_albedo{albedo*100:.0f}.csv"

# %% [markdown]
# ### FIXED SYSTEM PROPERTIES

# %%
pdc0_module=500             # module nominal power [W]
bifaciality=0.8             # bifaciality factor [-]
n_modules_row=2             # modules per row
pdc0=pdc0_module*n_modules_row              #nominal power of the module row 
n_pvrows=2                  # number of PV rows
module_length=1.094         #module length from datasheet
surface_azimuth=205         #module azimuth (from data)
gcr=module_length/pitch     #ground coverage ratio
              #panel height (can be changed at will)



# SAPM temperature model coefficients
a=-3.47                                    
b=-0.0594                                  
deltaT=3                                   
gamma_pdc=-0.0030                           # power temperature coefficient [1/C]
temp_ref=25                                 # reference cell temperature [C]


site_location= pvlib.location.Location(latitude=60.1887,
                                       longitude=24.8256,
                                       tz='UTC',
                                       altitude=12.0)

# %%
data=pd.read_csv(data_file_path)

data['datetime']=pd.to_datetime(data['datetime'], format='%Y/%m/%d %H:%M')
data= data.set_index('datetime')

data.index = data.index.tz_localize('UTC')

#remove duplicate entries in the index
data = data[~data.index.duplicated(keep='first')]

simulation_start = pd.to_datetime(START_DATE).tz_localize('UTC')
simulation_end = pd.to_datetime(END_DATE).tz_localize('UTC')

data = data.loc[simulation_start:simulation_end]

# %%
#now we calculate the solar position corresponding to the various time intervals of our weather dataset
solar_position=site_location.get_solarposition(times=data.index,
                                                 temperature=data['TAAVG1M'])

decomposed_irradiance=pvlib.irradiance.erbs_driesse(ghi=data['GIRRAVG1M'],
                                                     zenith=solar_position['zenith'],
                                                     datetime_or_doy=data.index
                                                     )

# %%
total_power=0
poa_front = {}
poa_back = {}
poa_front_absorbed = {}
poa_back_absorbed= {}
power_row = {}

#now we find the irradiance incident on the front and back of our modules

# Limit the pvfactors calculation to daylight hours: at night (sun below
# the horizon, apparent_zenith >= 90°) the form-factor matrix becomes
# singular and pvfactors raises a LinAlgError ("Singular matrix").
daytime_mask = (solar_position['apparent_zenith'] < 90) & (
    decomposed_irradiance['dni'].fillna(0) + decomposed_irradiance['dhi'].fillna(0) > 0
)

solar_position_day = solar_position.loc[daytime_mask]
decomposed_irradiance_day = decomposed_irradiance.loc[daytime_mask]
timestamps_day = data.index[daytime_mask]

#we use a for loop to calculate the irradiance on each module row 
for i in range(n_pvrows):
      index_observed_pvrow=i      #index of the pv row under consideration (0=first row)
      #we calculate the irradiance on the plane of array, incident back and front components and absorbed back and front components 
      poa_irradiance_front_day, poa_irradiance_back_day,poa_irradiance_front_absorbed_day,poa_irradiance_back_absorbed_day=pvlib.bifacial.pvfactors.pvfactors_timeseries(
                                                                               solar_azimuth=solar_position_day['azimuth'],
                                                                               solar_zenith=solar_position_day['apparent_zenith'],
                                                                               surface_azimuth=surface_azimuth,
                                                                               surface_tilt=surface_tilt,
                                                                               dni=decomposed_irradiance_day['dni'],
                                                                               dhi=decomposed_irradiance_day['dhi'],
                                                                               gcr=gcr,
                                                                               pvrow_height=pvrow_height,
                                                                               n_pvrows=n_pvrows,
                                                                               axis_azimuth=surface_azimuth+90,
                                                                               pvrow_width=module_length,
                                                                              albedo=albedo,
                                                                               timestamps=timestamps_day,
                                                                               index_observed_pvrow=index_observed_pvrow)

      #map the results back to the full time index: nighttime hours,
      #excluded from the pvfactors calculation, remain at zero (data.index contains
      #duplicate labels, so the positional .iloc is used instead of .reindex)
      poa_irradiance_front = pd.Series(0.0, index=data.index, dtype=float)
      poa_irradiance_back = pd.Series(0.0, index=data.index, dtype=float)
      poa_irradiance_front_absorbed = pd.Series(0.0, index=data.index, dtype=float)
      poa_irradiance_back_absorbed = pd.Series(0.0, index=data.index, dtype=float)
      daytime_pos = daytime_mask.values
      poa_irradiance_front.iloc[daytime_pos] = poa_irradiance_front_day.values
      poa_irradiance_back.iloc[daytime_pos] = poa_irradiance_back_day.values
      poa_irradiance_front_absorbed.iloc[daytime_pos] = poa_irradiance_front_absorbed_day.values
      poa_irradiance_back_absorbed.iloc[daytime_pos] = poa_irradiance_back_absorbed_day.values
      #we set all negative irradiance values to zero 
      poa_irradiance_front[poa_irradiance_front<0]=0 
      poa_irradiance_back[poa_irradiance_back<0]=0 
      poa_irradiance_front_absorbed[poa_irradiance_front_absorbed<0]=0 
      poa_irradiance_back_absorbed[poa_irradiance_back_absorbed<0]=0  
    
      #we create a mask for zenith values very close to 90°, to avoid unrealistic irradiance values caused by a cosine very close to zero 
      zenith_mask=(solar_position['apparent_zenith']>86) 
      poa_irradiance_front[zenith_mask]=0 
      poa_irradiance_back[zenith_mask]=0 
      poa_irradiance_front_absorbed[zenith_mask]=0 
      poa_irradiance_back_absorbed[zenith_mask]=0  
      
      
      if temperature_model == "module":
          module_temperature = (data[f"T{i * 2 + 1}"] + data[f"T{i * 2 + 2}"]) / 2.0
          cell_temperature = pvlib.temperature.sapm_cell_from_module(module_temperature = module_temperature, 
                                                                  poa_global = poa_irradiance_front_absorbed+poa_irradiance_back_absorbed*bifaciality, 
                                                                  deltaT = deltaT)

      elif temperature_model == "sapm":
          cell_temperature=pvlib.temperature.sapm_cell(poa_global=poa_irradiance_front_absorbed+poa_irradiance_back_absorbed*bifaciality,
                                                     temp_air=data['TAAVG1M'],
                                                     wind_speed=data['WSAVG2M'],
                                                     a=a,
                                                     b=b,
                                                     deltaT=deltaT)
      else:
          raise ValueError("temperature_model must be either 'module' or 'sapm'.")
      
      
      power_output=pvlib.pvsystem.pvwatts_dc(effective_irradiance=poa_irradiance_front_absorbed+poa_irradiance_back_absorbed*bifaciality,
                                             temp_cell=cell_temperature,
                                             pdc0=pdc0,
                                             gamma_pdc=gamma_pdc,
                                             temp_ref=temp_ref )

      #we fill the dataset containing the irradiance of the two module files 
      nome = f'row{i+1}'
      poa_front[nome]            = poa_irradiance_front
      poa_back[nome]             = poa_irradiance_back
      poa_front_absorbed[nome]   = poa_irradiance_front_absorbed
      poa_back_absorbed[nome]    = poa_irradiance_back_absorbed
      power_row[nome]            = power_output

      #now we sum the power values and the various irradiances of the two module files, to obtain the total production and incident irradiance
      total_power+=power_output

# %%
#we create a dataframe with the main results of the simulation
pv_simulation_results_df=pd.DataFrame({'total_poa_irradiance_front_row1 [W/m2]': poa_front['row1'],
                         'total_poa_irradiance_back_row1 [W/m2]': poa_back['row1'],
                         'total_poa_irradiance_front_absorbed_row1 [W/m2]': poa_front_absorbed['row1'],
                         'total_poa_irradiance_back_absorbed_row1 [W/m2]': poa_back_absorbed['row1'],
                         'total_poa_irradiance_front_row2 [W/m2]': poa_front['row2'],
                         'total_poa_irradiance_back_row2 [W/m2]': poa_back['row2'],
                         'total_poa_irradiance_front_absorbed_row2 [W/m2]': poa_front_absorbed['row2'],
                         'total_poa_irradiance_back_absorbed_row2 [W/m2]': poa_back_absorbed['row2'],
                         'power_output [W]': total_power,
                         'power_output_row1':power_row['row1'],
                         'power_output_row2':power_row['row2'],
                         'solar_azimuth [°]': solar_position['azimuth'],
                         'solar_apparent_zenith [deg]':solar_position['apparent_zenith']},
                         index=data.index,
                         )

#we export the dataframe with the results to csv
pv_simulation_results_df.to_csv(output_csv)
